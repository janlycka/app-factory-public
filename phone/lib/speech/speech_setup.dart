// Source: Idea to Repo, lib/speech/speech_setup.dart (commit f6dc56b). Changed for App Factory.
// What dictation needs before the mic can be used: the microphone
// permission and the speech model. Both are asked for when home first opens
// (the system's permission dialog, then the offer of the model), not only
// when the mic is first pressed; on the first launch that is after the
// setup page (ADR-020 section 3), so never two prompts at once. The model's state is shared by the start
// screen, the new-idea screen and Settings, so a download started anywhere
// shows on all of them. The model can also be saved to a file and opened
// from one.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'speech_input.dart';

/// What is being done with the model while [SpeechSetup.progress] runs.
enum ModelTask { downloading, opening, saving }

/// The answer to the offer of the model.
enum ModelChoice { download, downloadToFile, open }

class SpeechSetup extends ChangeNotifier {
  SpeechSetup(this.speech, {this.askMicrophone});

  final SpeechInput speech;

  /// The system's permission prompt the first time; just the answer after
  /// that. Null in tests that do not need it.
  final Future<bool> Function()? askMicrophone;

  /// Null until known.
  bool? _ready;
  bool? get ready => _ready;

  /// The download's (or the opening's, the saving's) progress, 0–1, while
  /// it runs.
  double? _progress;
  double? get progress => _progress;
  ModelTask? _task;
  ModelTask? get task => _task;
  bool get busy => _task != null;
  bool get downloading => _task == ModelTask.downloading;

  static const _readyMessage = 'The speech model is ready.';
  ({String text, bool success})? _notice;

  /// The latest model outcome, available to pages opened during or after it.
  String? get message => _notice?.text;

  void dismissSuccess() {
    if (_notice?.success != true) return;
    _notice = null;
    _changed();
  }

  var _started = false;
  var _offerOpen = false;
  var _disposed = false;

  /// At start: the mic permission, then (if missing) the offer of the
  /// model. Once per app run; later calls do nothing. A page without its
  /// own message line can show the result in a banner.
  Future<void> atStart(BuildContext context, {bool showBanner = true}) async {
    if (_started) return;
    _started = true;
    try {
      await askMicrophone?.call();
    } catch (_) {
      // Asked again when the mic is pressed.
    }
    if (await _checkModel()) {
      await download();
    } else if (_ready == false && !busy && context.mounted) {
      await offer(context);
    }
    if (!showBanner || _disposed || !context.mounted) return;
    if (message case final text?) {
      _showOnPage(context, text);
    }
  }

  /// Whether the model is there; one already on its way is followed.
  Future<bool> check() async {
    if (await _checkModel()) unawaited(download());
    return _ready ?? false;
  }

  /// Updates readiness and reports whether a system download can be followed.
  Future<bool> _checkModel() async {
    if (_disposed || busy) return false;
    final before = _ready;
    try {
      final ready = await speech.isModelReady();
      if (_disposed || busy || _ready != before) return false;
      if (ready != _ready) _notice = null;
      _ready = ready;
      _changed();
      return !ready &&
          await speech.isModelDownloading() &&
          !_disposed &&
          !busy &&
          _ready == false;
    } catch (_) {
      // Not known: offered as missing.
      if (!_disposed && !busy && _ready == before) {
        if (_ready == true) _notice = null;
        _ready = false;
        _changed();
      }
      return false;
    }
  }

  /// Asks whether to download the model (or to take it from a file); yes
  /// starts it in the background. Nothing while something is under way.
  Future<void> offer(BuildContext context) async {
    if (_disposed || busy || _offerOpen) return;
    final mb = (speech.modelBytes / 1e6).round();
    var metered = false;
    try {
      metered = await speech.isMetered();
    } catch (_) {
      // Not known: no warning.
    }
    if (_disposed || busy || _offerOpen || !context.mounted) return;
    _offerOpen = true;
    final ModelChoice? choice;
    try {
      choice = await showDialog<ModelChoice>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Download the speech model?'),
          content: Text(
            'Voice input runs on the phone with Whisper small: a one-off '
            'download of $mb MB. Nothing you say leaves the phone; only the '
            'text goes to the AI.'
            '${metered ? '\n\nYou are on mobile data.' : ''}',
          ),
          actions: [
            if (speech.canMoveModel)
              // Out of the way: most download it.
              PopupMenuButton<ModelChoice>(
                key: const Key('model options'),
                tooltip: 'More',
                icon: const Icon(Icons.more_horiz),
                onSelected: (c) => Navigator.pop(context, c),
                itemBuilder: (context) => const [
                  PopupMenuItem(
                    value: ModelChoice.downloadToFile,
                    child: ListTile(
                      leading: Icon(Icons.save_alt),
                      title: Text('Download and save to a file…'),
                    ),
                  ),
                  PopupMenuItem(
                    value: ModelChoice.open,
                    child: ListTile(
                      leading: Icon(Icons.folder_open),
                      title: Text('Open from a file…'),
                    ),
                  ),
                ],
              ),
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Not now'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, ModelChoice.download),
              child: const Text('Download'),
            ),
          ],
        ),
      );
    } finally {
      _offerOpen = false;
    }
    switch (choice) {
      case ModelChoice.download:
        await download();
      case ModelChoice.downloadToFile:
        await download(thenSave: true);
      case ModelChoice.open:
        await open();
      case null:
        break;
    }
  }

  /// Downloads the model in the background; with [thenSave], saves it to a
  /// file afterwards (to open on another phone, or after reinstalling,
  /// instead of downloading it again).
  Future<void> download({bool thenSave = false}) async {
    if (_disposed || busy) return;
    _start(ModelTask.downloading);
    String? error;
    try {
      await speech.downloadModel(
        onProgress: (p) {
          if (p < 1) _step(p);
        },
      );
      // The mic is enabled as soon as the download finishes.
      _ready = true;
    } on ModelDownloadError catch (e) {
      error = e.message;
    } catch (e) {
      error = 'Download failed: $e';
    } finally {
      _end(error: error, success: _readyMessage);
    }
    if (!_disposed && error == null && thenSave) await _saveWhenInFront();
  }

  /// The file picker needs the app in front: saved now, or once back.
  Future<void> _saveWhenInFront() async {
    final state = WidgetsBinding.instance.lifecycleState;
    if (state != null && state != AppLifecycleState.resumed) {
      final back = Completer<void>();
      final listener = AppLifecycleListener(onResume: back.complete);
      await back.future;
      listener.dispose();
    }
    await save();
  }

  /// Saves the downloaded model to a file the user picks.
  Future<void> save() async {
    if (_disposed || busy) return;
    final previous = _notice;
    _start(ModelTask.saving);
    String? error;
    String? success;
    try {
      if (await speech.saveModel(onProgress: _step)) {
        success = 'The speech model was saved.';
      } else if (previous?.text == _readyMessage) {
        success = _readyMessage;
      }
    } on ModelDownloadError catch (e) {
      error = e.message;
    } catch (e) {
      error = 'Saving failed: $e';
    } finally {
      _end(error: error, success: success);
    }
  }

  /// Opens the model from a file saved earlier, instead of downloading it;
  /// every file is checked before it is used.
  Future<void> open() async {
    if (_disposed || busy) return;
    _start(ModelTask.opening);
    String? error;
    String? success;
    try {
      if (await speech.openModel(onProgress: _step)) {
        _ready = true;
        success = _readyMessage;
      }
    } on ModelDownloadError catch (e) {
      error = e.message;
    } catch (e) {
      error = 'Opening failed: $e';
    } finally {
      _end(error: error, success: success);
    }
  }

  void _start(ModelTask task) {
    _task = task;
    _progress = 0;
    _notice = null;
    _changed();
  }

  void _step(double p) {
    _progress = p;
    _changed();
  }

  void _end({String? error, String? success}) {
    _task = null;
    _progress = null;
    _notice = switch ((error, success)) {
      (final error?, _) => (text: error, success: false),
      (_, final success?) => (text: success, success: true),
      _ => null,
    };
    _changed();
  }

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  void _showOnPage(BuildContext context, String text) {
    if (!context.mounted || ModalRoute.of(context)?.isCurrent != true) return;
    final messenger = ScaffoldMessenger.maybeOf(context);
    if (messenger == null) return;
    messenger.hideCurrentMaterialBanner();
    messenger.showMaterialBanner(
      MaterialBanner(
        content: Text(text),
        actions: [
          TextButton(
            onPressed: messenger.hideCurrentMaterialBanner,
            child: const Text('Dismiss'),
          ),
        ],
      ),
    );
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
