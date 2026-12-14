// M23 A3, A4 (docs/milestones/M23.criteria.md, ADR-026 sections 3 and 6): an app's pitch.
// With no pitch, [PitchScreen] starts one (when asked to) and shows "Drawing the pitch…",
// asking the engine every 3 s until it is ready or failed (the reason shown). When ready,
// the viewer: both pages as images, Present (the whole window, one page at a time), Download
// (to ~/Downloads, never over a file), Share (copy the PDF to the clipboard as a file with
// wl-copy or xclip, or show it in the file manager with xdg-open; no package) and Draw again.
// Showing the pages marks the pitch opened, once. Messages show in place, never a SnackBar.
import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'document_page.dart';
import 'help.dart';
import 'ribbon.dart';
import 'routes.dart';

/// Runs [executable] with [arguments], [input] written to its standard input, and returns
/// its exit code. Throws [ProcessException] when the program is not installed.
typedef InputRunner = Future<int> Function(String executable, List<String> arguments, {String? input});

/// The real runner. It waits for the program's exit only, not for its output: `wl-copy`
/// and `xclip` leave a process behind that serves the clipboard and keeps the pipes open.
Future<int> runWithInput(String executable, List<String> arguments, {String? input}) async {
  final process = await Process.start(executable, arguments);
  unawaited(process.stdout.drain<void>());
  unawaited(process.stderr.drain<void>());
  if (input != null) process.stdin.write(input);
  unawaited(process.stdin.close());
  return process.exitCode;
}

/// `<app>-pitch.pdf`: the title in lower case, every run of other characters a dash; the
/// app id when nothing is left.
String pitchFileName(String appTitle, String appId) {
  final slug = appTitle.toLowerCase().replaceAll(RegExp('[^a-z0-9]+'), '-').replaceAll(RegExp(r'^-+|-+$'), '');
  return '${slug.isEmpty ? appId : slug}-pitch.pdf';
}

/// Where a pitch PDF is saved: `<home>/Downloads`, made when missing; an existing file is
/// never replaced (`-2`, `-3`… before `.pdf`).
class PitchFiles {
  PitchFiles({String? home}) : home = home ?? Platform.environment['HOME'] ?? '.';

  final String home;

  String get folder => '$home/Downloads';

  /// Writes [bytes] as [fileName] or the first free `-n` name; returns the path.
  Future<String> save(Uint8List bytes, String fileName) async {
    await Directory(folder).create(recursive: true);
    final dot = fileName.lastIndexOf('.');
    final stem = dot > 0 ? fileName.substring(0, dot) : fileName;
    final ext = dot > 0 ? fileName.substring(dot) : '';
    for (var n = 1;; n++) {
      final file = File('$folder/${n == 1 ? fileName : '$stem-$n$ext'}');
      try {
        // Exclusive: fails when the file exists, so nothing is ever overwritten.
        await file.create(exclusive: true);
      } on FileSystemException {
        if (n > 999) rethrow;
        continue;
      }
      await file.writeAsBytes(bytes, flush: true);
      return file.path;
    }
  }

  Future<bool> exists(String path) => File(path).exists();
}

const drawingWords = 'Drawing the pitch…';

class PitchScreen extends StatefulWidget {
  const PitchScreen({
    super.key,
    required this.client,
    required this.appId,
    required this.appTitle,
    this.startIfNone = false,
    this.files,
    this.run,
    this.env,
  });

  final EngineClient client;
  final String appId;
  final String appTitle;

  /// Start drawing when the app has no pitch yet (the app page's Pitch button).
  final bool startIfNone;
  final PitchFiles? files;
  final InputRunner? run;

  /// The environment (WAYLAND_DISPLAY decides wl-copy or xclip); the process's own when null.
  final Map<String, String>? env;

  static const poll = Duration(seconds: 3);

  @override
  State<PitchScreen> createState() => _PitchScreenState();
}

class _PitchScreenState extends State<PitchScreen> {
  PitchStatus? _status;
  String? _loadError;
  Timer? _timer;
  bool _starting = false;
  bool _opened = false;
  Future<List<Uint8List?>>? _pages;
  String? _pagesFor;

  /// The last action's result (Download, Share, Draw again).
  String? _message;
  bool _messageIsError = false;
  bool _shareOpen = false;
  bool _busy = false;
  String? _savedPath;

  late final PitchFiles _files = widget.files ?? PitchFiles();
  InputRunner get _run => widget.run ?? runWithInput;
  Map<String, String> get _env => widget.env ?? Platform.environment;

  @override
  void initState() {
    super.initState();
    _first();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _first() async {
    await _load();
    if (widget.startIfNone && _status?.state == 'none') await _draw();
  }

  Future<void> _load() async {
    try {
      final status = await widget.client.appPitch(widget.appId);
      if (!mounted) return;
      setState(() {
        _status = status;
        _loadError = null;
      });
      _afterLoad();
    } on Object catch (e) {
      if (mounted) setState(() => _loadError = e is EngineRefused ? e.message : '$e');
      _schedule();
    }
  }

  void _afterLoad() {
    final status = _status!;
    if (status.isDrawing) {
      _schedule();
      return;
    }
    _timer?.cancel();
    if (status.isReady) {
      // A new pitch (Draw again) has new pages.
      final key = '${status.commit}|${status.updatedAt}';
      if (_pagesFor != key) {
        _pagesFor = key;
        _pages = Future.wait([
          for (var n = 1; n <= 2; n++)
            widget.client.pitchPage(widget.appId, n).catchError((Object _) => null),
        ]);
        _savedPath = null;
      }
      if (!_opened) {
        _opened = true;
        unawaited(widget.client.markPitchOpened(widget.appId).catchError((Object _) {}));
      }
    }
  }

  void _schedule() {
    _timer?.cancel();
    _timer = Timer(PitchScreen.poll, _load);
  }

  void _say(String text, {bool error = false}) {
    if (!mounted) return;
    setState(() {
      _message = text;
      _messageIsError = error;
    });
  }

  Future<void> _draw() async {
    setState(() {
      _starting = true;
      _message = null;
    });
    try {
      await widget.client.startPitch(widget.appId);
      if (!mounted) return;
      setState(() => _status = const PitchStatus(state: 'drawing'));
      _schedule();
    } on EngineRefused catch (e) {
      _say(e.message, error: true);
    } on Object catch (e) {
      _say('$e', error: true);
    } finally {
      if (mounted) setState(() => _starting = false);
    }
  }

  /// The saved PDF's path: the one saved before while it is still there, else a new save.
  /// Null after saying why not.
  Future<String?> _saved() async {
    final before = _savedPath;
    if (before != null && await _files.exists(before)) return before;
    final Uint8List? bytes;
    try {
      bytes = await widget.client.pitchPdf(widget.appId);
    } on Object catch (e) {
      _say('Could not fetch the PDF: $e', error: true);
      return null;
    }
    if (bytes == null) {
      _say('The engine has no PDF for this pitch. Draw it again.', error: true);
      return null;
    }
    try {
      return _savedPath = await _files.save(bytes, pitchFileName(widget.appTitle, widget.appId));
    } on FileSystemException catch (e) {
      _say('Could not save the PDF in ${_files.folder}: ${e.message}.', error: true);
      return null;
    }
  }

  Future<void> _guard(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await action();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _download() => _guard(() async {
    _savedPath = null; // Download always writes a new file.
    final path = await _saved();
    if (path != null) _say('Saved to $path.');
  });

  Future<void> _copy() => _guard(() async {
    final path = await _saved();
    if (path == null) return;
    final uri = '${Uri.file(path)}\r\n';
    final wayland = (_env['WAYLAND_DISPLAY'] ?? '').isNotEmpty;
    final tools = <(String, List<String>)>[
      ('wl-copy', ['--type', 'text/uri-list']),
      ('xclip', ['-selection', 'clipboard', '-t', 'text/uri-list']),
    ];
    for (final (exe, args) in wayland ? tools : tools.reversed.toList()) {
      try {
        final code = await _run(exe, args, input: uri);
        if (code == 0) {
          _say('Copied $path to the clipboard as a file. Paste it into a chat or a mail.');
        } else {
          _say('Saved to $path, but $exe ended with $code: not copied.', error: true);
        }
        return;
      } on ProcessException {
        continue;
      }
    }
    _say('Saved to $path, but neither wl-copy nor xclip is installed, so it is not copied. '
        'On Ubuntu: sudo apt install wl-clipboard.', error: true);
  });

  Future<void> _showFolder() => _guard(() async {
    final path = await _saved();
    if (path == null) return;
    final folder = File(path).parent.path;
    try {
      final code = await _run('xdg-open', [folder]);
      _say(code == 0
          ? 'Saved to $path and opened $folder in the file manager.'
          : 'Saved to $path, but xdg-open ended with $code.', error: code != 0);
    } on ProcessException {
      _say('Saved to $path, but xdg-open is not installed.', error: true);
    }
  });

  Future<void> _present(List<Uint8List> pages) => Navigator.of(context)
      .push(instantRoute<void>((_) => PitchPresentScreen(pages: pages, title: widget.appTitle)));

  Widget _button(String key, HelpTopic help, Widget button) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [KeyedSubtree(key: Key(key), child: button), HelpTip(help)],
  );

  Widget _drawing(ThemeData theme) => Column(
    mainAxisSize: MainAxisSize.min,
    children: [
      const SizedBox(width: 280, child: LinearProgressIndicator()),
      const SizedBox(height: 12),
      Text(drawingWords, key: const Key('pitch-drawing'), style: DocumentStyle(theme).heading),
      const SizedBox(height: 4),
      const Text('This takes a minute or two. You can leave this page; the pitch is drawn anyway.'),
    ],
  );

  Widget _notReady(ThemeData theme, PitchStatus status) {
    final colors = theme.colorScheme;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (status.isFailed)
          Text('The pitch was not drawn: ${status.reason ?? 'no reason given'}.',
              key: const Key('pitch-failed'), style: TextStyle(color: colors.error))
        else
          const Text('This app has no pitch yet.'),
        const SizedBox(height: 12),
        _button(
          'pitch-draw-again',
          HelpTopic.pitchDrawAgain,
          FilledButton(
            onPressed: _starting ? null : _draw,
            child: Text(status.isFailed ? 'Draw again' : 'Draw the pitch'),
          ),
        ),
      ],
    );
  }

  Widget _viewer(ThemeData theme) {
    final colors = theme.colorScheme;
    return FutureBuilder<List<Uint8List?>>(
      future: _pages,
      builder: (context, snap) {
        final pages = snap.data;
        final shown = [for (final p in pages ?? const <Uint8List?>[]) ?p];
        final buttons = Wrap(
          spacing: 16,
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            _button(
              'pitch-present',
              HelpTopic.pitchPresent,
              FilledButton.icon(
                onPressed: shown.isEmpty ? null : () => _present(shown),
                icon: const Icon(Icons.slideshow),
                label: const Text('Present'),
              ),
            ),
            _button(
              'pitch-download',
              HelpTopic.pitchDownload,
              OutlinedButton.icon(
                onPressed: _busy ? null : _download,
                icon: const Icon(Icons.download),
                label: const Text('Download'),
              ),
            ),
            _button(
              'pitch-share',
              HelpTopic.pitchShare,
              OutlinedButton.icon(
                onPressed: _busy ? null : () => setState(() => _shareOpen = !_shareOpen),
                icon: const Icon(Icons.share),
                label: const Text('Share'),
              ),
            ),
            _button(
              'pitch-draw-again',
              HelpTopic.pitchDrawAgain,
              TextButton.icon(
                onPressed: _starting ? null : _draw,
                icon: const Icon(Icons.refresh),
                label: const Text('Draw again'),
              ),
            ),
          ],
        );
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            buttons,
            if (_shareOpen)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Wrap(
                  key: const Key('pitch-share-choices'),
                  spacing: 12,
                  children: [
                    OutlinedButton.icon(
                      key: const Key('pitch-share-copy'),
                      onPressed: _busy ? null : () {
                        setState(() => _shareOpen = false);
                        _copy();
                      },
                      icon: const Icon(Icons.content_copy),
                      label: const Text('Copy the file'),
                    ),
                    OutlinedButton.icon(
                      key: const Key('pitch-share-folder'),
                      onPressed: _busy ? null : () {
                        setState(() => _shareOpen = false);
                        _showFolder();
                      },
                      icon: const Icon(Icons.folder_open),
                      label: const Text('Show in the file manager'),
                    ),
                  ],
                ),
              ),
            if (_message != null)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(_message!,
                    key: const Key('pitch-message'),
                    style: TextStyle(color: _messageIsError ? colors.error : colors.onSurface)),
              ),
            const SizedBox(height: 16),
            if (pages == null) const LinearProgressIndicator(),
            if (pages != null)
              LayoutBuilder(
                builder: (context, constraints) {
                  final side = constraints.maxWidth >= 1400;
                  final width = side ? (constraints.maxWidth - 24) / 2 : constraints.maxWidth;
                  return Wrap(
                    spacing: 24,
                    runSpacing: 24,
                    children: [
                      for (var i = 0; i < pages.length; i++)
                        SizedBox(width: width, child: _page(i + 1, pages[i], colors)),
                    ],
                  );
                },
              ),
          ],
        );
      },
    );
  }

  Widget _page(int n, Uint8List? bytes, ColorScheme colors) {
    final Widget body = bytes == null
        ? AspectRatio(
            aspectRatio: 297 / 210,
            child: ColoredBox(
              color: colors.surfaceContainerHighest,
              child: Center(child: Text('Page $n could not be read.')),
            ),
          )
        : Image.memory(bytes, key: Key('pitch-page-$n'), fit: BoxFit.contain, gaplessPlayback: true);
    return Material(
      elevation: 1,
      color: Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(DocumentStyle.radius),
        side: BorderSide(color: DocumentStyle.of(context).edge),
      ),
      clipBehavior: Clip.antiAlias,
      child: body,
    );
  }

  @override
  Widget build(BuildContext context) => FactoryScaffold(
    title: 'Pitch',
    crumb: widget.appTitle,
    help: HelpTopic.pitch,
    // M25 R4: the document page's background and body text. M34 T1: everything here sits
    // straight on the navy, so it takes the page's theme (light words and accents).
    body: OnPage(
      child: Builder(
        builder: (context) {
          final theme = Theme.of(context);
          return DefaultTextStyle.merge(
            style: DocumentStyle(theme).body,
            child: SizedBox.expand(child: _body(theme)),
          );
        },
      ),
    ),
  );

  Widget _body(ThemeData theme) {
    final status = _status;
    final Widget body;
    if (status == null) {
      body = _loadError == null
          ? const Center(child: CircularProgressIndicator())
          : Center(child: Text(_loadError!, style: TextStyle(color: theme.colorScheme.error)));
    } else if (status.isReady) {
      body = LayoutBuilder(
        builder: (context, constraints) => SingleChildScrollView(
          padding: EdgeInsets.all(DocumentStyle.pageMargin(constraints.maxWidth)),
          child: _viewer(theme),
        ),
      );
    } else {
      body = Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (status.isDrawing) _drawing(theme) else _notReady(theme, status),
            if (_message != null)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text(_message!, key: const Key('pitch-message'),
                    style: TextStyle(color: theme.colorScheme.error)),
              ),
          ],
        ),
      );
    }
    return body;
  }
}

/// The pitch on the whole window, one page at a time: → , space or a click on the right
/// half for the next page, ← or a click on the left half for the one before; Esc leaves.
class PitchPresentScreen extends StatefulWidget {
  /// M48 K2: how many slide shows are open; while one is, PageDown and PageUp turn its
  /// slides and do not switch the app's tabs.
  static int showing = 0;

  const PitchPresentScreen({super.key, required this.pages, required this.title});

  final List<Uint8List> pages;
  final String title;

  @override
  State<PitchPresentScreen> createState() => _PitchPresentScreenState();
}

class _PitchPresentScreenState extends State<PitchPresentScreen> {
  int _at = 0;

  @override
  void initState() {
    super.initState();
    PitchPresentScreen.showing++;
  }

  @override
  void dispose() {
    PitchPresentScreen.showing--;
    super.dispose();
  }

  void _move(int by) => setState(() => _at = (_at + by).clamp(0, widget.pages.length - 1));

  @override
  Widget build(BuildContext context) {
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.arrowRight): () => _move(1),
        const SingleActivator(LogicalKeyboardKey.arrowDown): () => _move(1),
        const SingleActivator(LogicalKeyboardKey.pageDown): () => _move(1),
        const SingleActivator(LogicalKeyboardKey.space): () => _move(1),
        const SingleActivator(LogicalKeyboardKey.arrowLeft): () => _move(-1),
        const SingleActivator(LogicalKeyboardKey.arrowUp): () => _move(-1),
        const SingleActivator(LogicalKeyboardKey.pageUp): () => _move(-1),
        const SingleActivator(LogicalKeyboardKey.escape): () => Navigator.of(context).pop(),
      },
      child: Focus(
        autofocus: true,
        child: Scaffold(
          backgroundColor: Colors.black,
          body: LayoutBuilder(
            builder: (context, constraints) => GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTapUp: (d) => _move(d.localPosition.dx < constraints.maxWidth / 2 ? -1 : 1),
              child: Stack(
                children: [
                  Positioned.fill(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Image.memory(
                        widget.pages[_at],
                        key: const Key('present-page'),
                        fit: BoxFit.contain,
                        gaplessPlayback: true,
                      ),
                    ),
                  ),
                  Positioned(
                    right: 24,
                    bottom: 16,
                    child: Text(
                      '${_at + 1} / ${widget.pages.length}',
                      key: const Key('present-number'),
                      style: const TextStyle(color: Colors.white70, fontSize: 16),
                    ),
                  ),
                  Positioned(
                    left: 24,
                    bottom: 16,
                    child: Text(
                      'Esc leaves · ← → move',
                      style: TextStyle(color: Colors.white.withValues(alpha: 0.4), fontSize: 13),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
