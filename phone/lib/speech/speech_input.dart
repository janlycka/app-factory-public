// Source: Idea to Repo, lib/speech/speech_input.dart (commit f6dc56b). Changed for App Factory.
// What the input screen uses for the mic button: start listening, get the
// words a phrase at a time, stop. Whisper on the device in the app; a fake in
// widget tests.
import 'dart:async';

import 'dart:io';

import 'dictation.dart';
import 'mic.dart';
import 'model_download.dart';
import 'model_files.dart';
import 'whisper.dart';
import 'whisper_model.dart';

export 'whisper.dart' show TranscribeError;
export 'whisper_model.dart' show ModelDownloadError;

/// The microphone may not be used (the user said no, or turned it off).
class MicPermissionDenied implements Exception {
  const MicPermissionDenied();

  String get message =>
      'The app may not use the microphone. Allow it in Settings.';
}

abstract interface class SpeechInput {
  /// The model is downloaded and checked, so [start] can begin at once.
  Future<bool> isModelReady();

  /// The size of the model download, in bytes.
  int get modelBytes;

  /// Downloads the model (first use), reporting [onProgress] from 0.0 to
  /// 1.0. Throws a [ModelDownloadError] the user can read. A download
  /// already on its way (e.g. from an earlier start) is continued, not
  /// started again.
  Future<void> downloadModel({void Function(double progress)? onProgress});

  /// The model is being downloaded (perhaps since an earlier start, by the
  /// system while the app was away): [downloadModel] follows it.
  Future<bool> isModelDownloading();

  /// The phone is on a metered connection (mobile data) right now.
  Future<bool> isMetered();

  /// The model can be saved to a file and opened from one ([saveModel],
  /// [openModel]).
  bool get canMoveModel;

  /// Saves the downloaded model to a file the user picks, reporting
  /// [onProgress] from 0.0 to 1.0. False when they cancelled. Throws a
  /// [ModelDownloadError] the user can read.
  Future<bool> saveModel({void Function(double progress)? onProgress});

  /// Opens the model from a file saved by [saveModel], instead of
  /// downloading it; checks every file. False when the user cancelled.
  /// Throws a [ModelDownloadError] the user can read.
  Future<bool> openModel({void Function(double progress)? onProgress});

  /// Starts listening at once. Call [downloadModel] first; a missing model
  /// ends the phrases with a [ModelDownloadError]. Throws
  /// [MicPermissionDenied] when the mic may not be used.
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

/// Whisper small on the device. One dictation at a time: a second one waits
/// for the first, so the model is never loaded twice at once.
///
/// With [downloads] (Android's DownloadManager) the model is downloaded by
/// the system into its folder (see model_download.dart); without, by the
/// app over HTTP (desktop, tests).
class WhisperSpeechInput implements SpeechInput {
  WhisperSpeechInput({
    Microphone Function()? microphone,
    Future<WhisperModel> Function()? model,
    Future<PhraseEngine> Function(WhisperPaths paths)? startPhrases,
    String Function()? language,
    SystemDownloads? downloads,
    this._files,
    this._downloadTitle,
  }) : _language = language ?? (() => 'en'),
       _microphone = microphone ?? RecordMicrophone.new,
       _model =
           model ??
           (downloads == null
               ? appWhisperModel
               : () => _systemModel(downloads)),
       _startPhrases = startPhrases ?? WhisperPhrases.start,
       _system = downloads;

  final Microphone Function() _microphone;
  final Future<WhisperModel> Function() _model;
  final SystemDownloads? _system;
  final ModelFileStore? _files;
  final String Function()? _downloadTitle;
  ModelDownloads? _downloads;

  /// The model in the system's download folder; one downloaded earlier into
  /// the app's private storage (before DownloadManager) is kept and used.
  static Future<WhisperModel> _systemModel(SystemDownloads system) async {
    final earlier = await appWhisperModel();
    if (await earlier.isReady()) return earlier;
    return WhisperModel(
      directory: Directory('${await system.directory()}/whisper'),
    );
  }

  /// The one downloader (null without the system's downloads).
  Future<ModelDownloads?> _downloader() async {
    final system = _system;
    if (system == null) return null;
    return _downloads ??= ModelDownloads(
      model: await _model(),
      system: system,
      title: _downloadTitle,
    );
  }

  final Future<PhraseEngine> Function(WhisperPaths paths) _startPhrases;

  /// The dictation language, read at each start (it may change).
  final String Function() _language;
  Future<void> _previous = Future.value();
  Future<void>? _downloading;

  @override
  int get modelBytes => whisperSmallFiles.fold(0, (sum, f) => sum + f.size);

  @override
  Future<bool> isModelReady() async {
    // Files the system finished meanwhile are checked here.
    if (await _downloader() case final d?) return d.check();
    return (await _model()).isReady();
  }

  @override
  Future<bool> isModelDownloading() async {
    if (_downloading != null) return true;
    if (await _downloader() case final d?) return d.isDownloading();
    return false;
  }

  @override
  Future<bool> isMetered() async {
    if (await _downloader() case final d?) return d.isMetered();
    return false;
  }

  @override
  bool get canMoveModel => _files != null;

  @override
  Future<bool> saveModel({void Function(double progress)? onProgress}) async {
    final files = _files;
    if (files == null) return false;
    final model = await _model();
    if (!await model.isReady()) {
      throw ModelDownloadError('The speech model is not downloaded yet.');
    }
    return files.save(
      directory: model.directory.path,
      names: [for (final f in model.files) f.name],
      fileName: WhisperModel.savedName,
      total: model.totalBytes,
      onProgress: onProgress,
    );
  }

  @override
  Future<bool> openModel({void Function(double progress)? onProgress}) async {
    final files = _files;
    if (files == null) return false;
    final model = await _model();
    await model.directory.create(recursive: true);
    const suffix = '.opened';
    final got = await files.open(
      directory: model.directory.path,
      names: [for (final f in model.files) f.name],
      suffix: suffix,
      total: model.totalBytes,
      onProgress: onProgress,
    );
    if (got == null) return false;
    await model.adopt(suffix);
    // A download still on its way is not needed any more.
    if (await _downloader() case final d?) await d.cancel();
    return true;
  }

  @override
  Future<void> downloadModel({void Function(double progress)? onProgress}) {
    // One download at a time; a second caller waits for the same one.
    return _downloading ??= () async {
      try {
        if (await _downloader() case final d?) {
          await d.download(onProgress: onProgress);
        } else {
          await (await _model()).ensureDownloaded(onProgress: onProgress);
        }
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
      final engine = await _startPhrases(
        WhisperPaths.of(model, language: _language()),
      );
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
