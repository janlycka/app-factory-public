// Source: Idea to Repo, lib/speech/speech_setup.dart (commit f6dc56b). Changed for App Factory.
// M53 M1: ported to the desktop from App Factory's phone/lib/speech/speech_setup.dart
// (itself from Idea to Repo). Kept: whether the model is there, the one-time offer of
// the download and its progress. Dropped (phone only): the start-up permission prompt,
// the metered warning, saving to and opening from a file, the system's downloads.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../ui/document_dialog.dart';
import 'speech_input.dart';

class SpeechSetup extends ChangeNotifier {
  SpeechSetup(this.speech);

  final SpeechInput speech;

  /// Null until known.
  bool? _ready;
  bool? get ready => _ready;

  /// The download's progress, 0–1, while it runs.
  double? _progress;
  double? get progress => _progress;
  bool get busy => _progress != null;

  static const readyMessage = 'The speech model is ready.';
  ({String text, bool success})? _notice;

  /// The latest model outcome.
  String? get message => _notice?.text;

  void dismissSuccess() {
    if (_notice?.success != true) return;
    _notice = null;
    _changed();
  }

  var _offerOpen = false;
  var _disposed = false;

  /// Whether the model is there.
  Future<bool> check() async {
    if (_disposed || busy) return _ready ?? false;
    try {
      final ready = await speech.isModelReady();
      if (_disposed || busy) return ready;
      if (ready != _ready) _notice = null;
      _ready = ready;
    } catch (_) {
      _ready = false; // not known: offered as missing
    }
    _changed();
    return _ready ?? false;
  }

  /// Asks whether to download the model; yes starts it in the background.
  Future<void> offer(BuildContext context) async {
    if (_disposed || busy || _offerOpen || !context.mounted) return;
    final mb = (speech.modelBytes / 1e6).round();
    _offerOpen = true;
    final bool? yes;
    try {
      yes = await showDialog<bool>(
        context: context,
        // M27 S3: the app's one dialog look.
        builder: (context) => DocumentDialog(
          key: const Key('speech-model-offer'),
          title: 'Download the speech model?',
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Not now')),
            FilledButton(
              key: const Key('speech-model-download'),
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Download'),
            ),
          ],
          children: [
            Text(
              'Dictation runs on this computer with Whisper small: a one-off download of '
              '$mb MB. Nothing you say leaves the computer; only the text goes to the engine.',
            ),
          ],
        ),
      );
    } finally {
      _offerOpen = false;
    }
    if (yes == true) await download();
  }

  /// Downloads the model in the background.
  Future<void> download() async {
    if (_disposed || busy) return;
    _progress = 0;
    _notice = null;
    _changed();
    String? error;
    try {
      await speech.downloadModel(onProgress: (p) {
        if (p < 1 && !_disposed) {
          _progress = p;
          _changed();
        }
      });
      // The mic is usable as soon as the download finishes.
      _ready = true;
    } on ModelDownloadError catch (e) {
      error = e.message;
    } catch (e) {
      error = 'Download failed: $e';
    } finally {
      _progress = null;
      _notice = error != null ? (text: error, success: false) : (text: readyMessage, success: true);
      _changed();
    }
  }

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
