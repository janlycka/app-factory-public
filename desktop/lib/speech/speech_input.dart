// Source: Idea to Repo, lib/speech/speech_input.dart (commit f6dc56b). Changed for App Factory.
// M53 M1: ported to the desktop from App Factory's phone/lib/speech/speech_input.dart
// (itself from Idea to Repo). The desktop downloads the model over HTTP itself (no
// Android DownloadManager), and has no saving to or opening from a file.
// What the New idea page uses for the mic: start listening, get the words a phrase at a
// time, stop. Whisper on the device in the app; a scripted source in widget tests.
import 'dart:async';

import 'dictation.dart';
import 'mic.dart';
import 'whisper.dart';
import 'whisper_model.dart';

export 'whisper.dart' show TranscribeError;
export 'whisper_model.dart' show ModelDownloadError;

/// The microphone may not be used (no input device, or the system said no).
class MicPermissionDenied implements Exception {
  const MicPermissionDenied();

  String get message => 'The app may not use the microphone. Check the sound settings.';
}

abstract interface class SpeechInput {
  /// The model is downloaded and checked, so [start] can begin at once.
  Future<bool> isModelReady();

  /// The size of the model download, in bytes.
  int get modelBytes;

  /// Downloads the model (first use), reporting [onProgress] from 0.0 to 1.0. Throws a
  /// [ModelDownloadError] the user can read. A download already on its way is followed,
  /// not started again.
  Future<void> downloadModel({void Function(double progress)? onProgress});

  /// Starts listening at once. Call [downloadModel] first; a missing model ends the
  /// phrases with a [ModelDownloadError]. Throws [MicPermissionDenied] when the mic may
  /// not be used.
  Future<SpeechSession> start();
}

abstract interface class SpeechSession {
  /// Each phrase's words, in order. Ends after [stop] once the last phrase is
  /// transcribed, or at once on [cancel]. An error (a [TranscribeError], a
  /// [ModelDownloadError]) ends it too.
  Stream<String> get phrases;

  /// Stop listening; the rest of what was said still comes on [phrases].
  Future<void> stop();

  /// Stop listening and drop everything not yet shown.
  Future<void> cancel();
}

/// Whisper small on the device. One dictation at a time: a second one waits for the
/// first, so the model is never loaded twice at once.
class WhisperSpeechInput implements SpeechInput {
  WhisperSpeechInput({
    Microphone Function()? microphone,
    Future<WhisperModel> Function()? model,
    Future<PhraseEngine> Function(WhisperPaths paths)? startPhrases,
    String Function()? language,
  })  : _language = language ?? (() => 'en'),
        _microphone = microphone ?? RecordMicrophone.new,
        _model = model ?? appWhisperModel,
        _startPhrases = startPhrases ?? WhisperPhrases.start;

  final Microphone Function() _microphone;
  final Future<WhisperModel> Function() _model;
  final Future<PhraseEngine> Function(WhisperPaths paths) _startPhrases;

  /// The dictation language, read at each start.
  final String Function() _language;
  Future<void> _previous = Future.value();
  Future<void>? _downloading;

  @override
  int get modelBytes => whisperSmallFiles.fold(0, (sum, f) => sum + f.size);

  @override
  Future<bool> isModelReady() async => (await _model()).isReady();

  @override
  Future<void> downloadModel({void Function(double progress)? onProgress}) {
    // One download at a time; a second caller waits for the same one.
    return _downloading ??= () async {
      try {
        await (await _model()).ensureDownloaded(onProgress: onProgress);
      } finally {
        _downloading = null;
      }
    }();
  }

  @override
  Future<SpeechSession> start() async {
    final mic = _microphone();
    if (!await mic.hasPermission()) {
      await mic.dispose();
      throw const MicPermissionDenied();
    }
    final Dictation dictation;
    try {
      dictation = Dictation(await mic.start());
    } catch (_) {
      await mic.dispose();
      rethrow;
    }
    final turn = _oneAtATime(() async {
      if (dictation.isCancelled) return;
      final model = await _model();
      if (!await model.isReady()) {
        throw ModelDownloadError('The speech model is not downloaded yet.');
      }
      if (dictation.isCancelled) return;
      final engine = await _startPhrases(WhisperPaths.of(model, language: _language()));
      try {
        await dictation.run(engine);
      } finally {
        await engine.free();
      }
    });
    unawaited(
      turn.catchError((Object error) {
        dictation.fail(error);
        unawaited(mic.stop());
      }),
    );
    return _Session(dictation, mic);
  }

  /// Runs [work] once every earlier call has finished, failed or not.
  Future<T> _oneAtATime<T>(Future<T> Function() work) {
    final result = _previous.then((_) => work());
    _previous = result.then<void>((_) {}, onError: (_) {});
    return result;
  }
}

class _Session implements SpeechSession {
  _Session(this._dictation, this._mic) {
    // Release the microphone once the phrases are over, however they end.
    _phrases = _dictation.phrases.transform(
      StreamTransformer.fromHandlers(
        handleDone: (sink) {
          unawaited(_release());
          sink.close();
        },
      ),
    );
  }

  final Dictation _dictation;
  final Microphone _mic;
  late final Stream<String> _phrases;
  var _released = false;

  @override
  Stream<String> get phrases => _phrases;

  @override
  Future<void> stop() => _mic.stop();

  @override
  Future<void> cancel() async {
    await _dictation.cancel();
    await _release();
  }

  Future<void> _release() async {
    if (_released) return;
    _released = true;
    await _mic.stop();
    await _mic.dispose();
  }
}
