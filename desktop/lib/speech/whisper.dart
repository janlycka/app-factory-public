// Source: Idea to Repo, lib/speech/whisper.dart (commit f6dc56b). Changed for App Factory.
// M53 M1: ported to the desktop from App Factory's phone/lib/speech/whisper.dart (itself from Idea to Repo).
// Whisper small (multilingual) on the device, through sherpa-onnx.
// Live dictation only, with the small model, in the language chosen in the
// settings (English, German, French, Czech).
//
// The model files are downloaded on first use into
// `<application support>/whisper` (whisper_model.dart); on the desktop that is
// `$XDG_DATA_HOME/dev.appfactory.desktop/whisper` (path_provider's place, found
// without it: desktopSupportDirectory). The VAD and Whisper
// are loaded once in one isolate that lives for the whole dictation, because
// sherpa's calls are synchronous and slow: the microphone's samples go in,
// each finished phrase's text comes out.
import 'dart:async';
import 'dart:io';
import 'dart:isolate';
import 'dart:typed_data';

import 'package:sherpa_onnx/sherpa_onnx.dart' as so;

import 'dictation.dart' show PhraseEngine;
import 'pieces.dart';
import 'whisper_model.dart';

/// A transcription failed; [message] says why, in words for the user.
class TranscribeError implements Exception {
  TranscribeError(this.message);

  final String message;

  @override
  String toString() => 'TranscribeError: $message';
}

/// The desktop app's application id (linux/CMakeLists.txt's APPLICATION_ID).
const desktopApplicationId = 'dev.appfactory.desktop';

/// Where path_provider's getApplicationSupportDirectory points on Linux:
/// `$XDG_DATA_HOME/<application id>`, else `~/.local/share/<application id>`.
/// M53: worked out here, so the desktop needs no path_provider.
String desktopSupportDirectory(Map<String, String> env) {
  final data = env['XDG_DATA_HOME'];
  final base = data != null && data.isNotEmpty
      ? data
      : '${env['HOME'] ?? '.'}/.local/share';
  return '$base/$desktopApplicationId';
}

/// The app's model folder: `<application support>/whisper`.
Future<WhisperModel> appWhisperModel() async => WhisperModel(
  directory: Directory(
    '${desktopSupportDirectory(Platform.environment)}/whisper',
  ),
);

/// Where the model files are; sent to the transcription isolate.
class WhisperPaths {
  const WhisperPaths({
    required this.encoder,
    required this.decoder,
    required this.tokens,
    required this.vad,
    this.language = 'en',
  });

  /// The files of a downloaded [WhisperModel] of Whisper small, to be
  /// heard in [language] (en, de, fr, cs).
  WhisperPaths.of(WhisperModel model, {this.language = 'en'})
    : encoder = model.path('small-encoder.int8.onnx'),
      decoder = model.path('small-decoder.int8.onnx'),
      tokens = model.path('small-tokens.txt'),
      vad = model.path('silero_vad.onnx');

  final String encoder;
  final String decoder;
  final String tokens;
  final String vad;

  /// The spoken language, as a Whisper code.
  final String language;
}

/// The message when Whisper returns no words.
const nothingHeard = 'Nothing was heard.';

/// Whisper small loaded for [WhisperPaths.language] (chosen in the
/// settings); a [TranscribeError] when it cannot start.
so.OfflineRecognizer _recognizer(WhisperPaths paths) {
  try {
    return so.OfflineRecognizer(
      so.OfflineRecognizerConfig(
        model: so.OfflineModelConfig(
          whisper: so.OfflineWhisperModelConfig(
            encoder: paths.encoder,
            decoder: paths.decoder,
            language: paths.language,
            task: 'transcribe',
          ),
          tokens: paths.tokens,
          modelType: 'whisper',
          numThreads: 4,
          debug: false,
        ),
      ),
    );
  } catch (error) {
    throw TranscribeError('Whisper could not start: $error');
  }
}

/// Whisper's raw text for [samples].
String _decode(so.OfflineRecognizer recognizer, Float32List samples) {
  final stream = recognizer.createStream();
  try {
    stream.acceptWaveform(samples: samples, sampleRate: pieceSampleRate);
    recognizer.decode(stream);
    return recognizer.getResult(stream).text;
  } finally {
    stream.free();
  }
}

/// The VAD's window: 512 samples (32 ms).
const _window = 512;

/// Silero VAD v4; a [TranscribeError] when it cannot start. Speech longer
/// than [maxSpeechSeconds] is cut at the next short dip.
so.VoiceActivityDetector _vad(
  String vadModel, {
  required double maxSpeechSeconds,
}) {
  final config = so.VadModelConfig(
    sileroVad: so.SileroVadModelConfig(
      model: vadModel,
      windowSize: _window,
      maxSpeechDuration: maxSpeechSeconds,
    ),
    sampleRate: pieceSampleRate,
    debug: false,
  );
  try {
    return so.VoiceActivityDetector(config: config, bufferSizeInSeconds: 60);
  } catch (error) {
    throw TranscribeError('The speech finder could not start: $error');
  }
}

/// The longest phrase in a live dictation before the VAD cuts it at the next
/// short dip: 8 s, so a phrase shows within about a second of its end (a
/// 5 s phrase took 0.7 s on the owner's phone, 2026-11-02).
const livePhraseSeconds = 8.0;

/// How much audio a live dictation keeps for the next phrase's start: 60 s,
/// the VAD's own buffer.
const _keptSamples = 60 * pieceSampleRate;

/// Silero VAD and Whisper loaded once, in their own isolate, for one live
/// dictation. Requests are answered one at a time, in order.
class WhisperPhrases implements PhraseEngine {
  WhisperPhrases._(this._replies) {
    _replies.listen(_onReply);
  }

  /// Spawns the isolate and loads the models; a [TranscribeError] when they
  /// cannot start. [nativeLibrary]: null in the app, the host build in tests.
  static Future<PhraseEngine> start(
    WhisperPaths paths, {
    String? nativeLibrary,
  }) async {
    final replies = ReceivePort();
    final engine = WhisperPhrases._(replies);
    final ready = engine._expect();
    try {
      await Isolate.spawn(
        _phraseWorker,
        (replies.sendPort, paths, nativeLibrary),
        onExit: replies.sendPort,
        onError: replies.sendPort,
      );
    } catch (error) {
      replies.close();
      throw TranscribeError('Whisper could not start: $error');
    }
    final reply = await ready;
    engine._requests = (reply as _Ready).requests;
    return engine;
  }

  final ReceivePort _replies;
  late final SendPort _requests;
  Completer<Object>? _pending;
  var _ended = false;

  @override
  Future<List<String>> accept(Float32List samples) async =>
      ((await _ask(samples)) as _Texts).texts;

  @override
  Future<List<String>> flush() async =>
      ((await _ask(const _Flush())) as _Texts).texts;

  @override
  Future<void> free() async {
    if (_ended) return;
    await _ask(const _Free());
  }

  Future<Object> _ask(Object request) {
    if (_ended) throw TranscribeError('Whisper has stopped.');
    final reply = _expect();
    _requests.send(request);
    return reply;
  }

  Future<Object> _expect() => (_pending = Completer<Object>()).future;

  void _onReply(Object? message) {
    final pending = _pending;
    _pending = null;
    switch (message) {
      case _Failed(:final error):
        pending?.completeError(error);
      case _Ready() || _Texts():
        pending?.complete(message);
      case _Freed():
        _end();
        pending?.complete(message);
      case null: // the isolate ended
        _end();
        pending?.completeError(
          TranscribeError('Whisper stopped unexpectedly.'),
        );
      case [final error, _]: // an uncaught error in the isolate
        pending?.completeError(TranscribeError('Whisper failed: $error'));
    }
  }

  void _end() {
    _ended = true;
    _replies.close();
  }
}

/// The isolate's side: loads the models, then answers samples, flush and
/// free until freed.
void _phraseWorker((SendPort, WhisperPaths, String?) start) {
  final (reply, paths, nativeLibrary) = start;
  TranscribeError failure(Object error) => error is TranscribeError
      ? error
      : TranscribeError('Whisper failed: $error');
  final _LivePhrases phrases;
  try {
    so.initBindings(nativeLibrary); // bindings are per isolate
    phrases = _LivePhrases.load(paths);
  } catch (error) {
    reply.send(_Failed(failure(error)));
    return;
  }
  final requests = ReceivePort();
  reply.send(_Ready(requests.sendPort));
  requests.listen((request) {
    try {
      switch (request) {
        case Float32List samples:
          reply.send(_Texts(phrases.accept(samples)));
        case _Flush():
          reply.send(_Texts(phrases.flush()));
        case _Free():
          phrases.free();
          requests.close();
          reply.send(const _Freed());
      }
    } catch (error) {
      reply.send(_Failed(failure(error)));
    }
  });
}

/// The VAD over the microphone's samples, and Whisper on each phrase it ends.
class _LivePhrases {
  _LivePhrases(this._finder, this._whisper);

  factory _LivePhrases.load(WhisperPaths paths) {
    final vad = _vad(paths.vad, maxSpeechSeconds: livePhraseSeconds);
    try {
      return _LivePhrases(vad, _recognizer(paths));
    } catch (_) {
      vad.free();
      rethrow;
    }
  }

  final so.VoiceActivityDetector _finder;
  final so.OfflineRecognizer _whisper;

  /// The recent audio: [_buffer] holds samples [_offset] to [_total].
  var _buffer = Float32List(0);
  var _offset = 0;
  var _total = 0;

  /// Samples not yet a whole VAD window.
  var _partial = Float32List(0);

  List<String> accept(Float32List samples) {
    _keep(samples);
    final joined = Float32List(_partial.length + samples.length)
      ..setAll(0, _partial)
      ..setAll(_partial.length, samples);
    var at = 0;
    final texts = <String>[];
    for (; at + _window <= joined.length; at += _window) {
      _finder.acceptWaveform(Float32List.sublistView(joined, at, at + _window));
      texts.addAll(_take());
    }
    _partial = Float32List.fromList(Float32List.sublistView(joined, at));
    return texts;
  }

  List<String> flush() {
    final texts = <String>[];
    if (_partial.isNotEmpty) {
      // The last window, padded with silence.
      _finder.acceptWaveform(Float32List(_window)..setAll(0, _partial));
      _partial = Float32List(0);
      texts.addAll(_take());
    }
    _finder.flush();
    texts.addAll(_take());
    return texts;
  }

  void free() {
    _finder.free();
    _whisper.free();
  }

  /// Each finished phrase, widened by the audio around it and decoded.
  List<String> _take() {
    final texts = <String>[];
    while (!_finder.isEmpty()) {
      final segment = _finder.front();
      final start = segment.start - _offset;
      final speech = Piece(start, Float32List.fromList(segment.samples));
      _finder.pop();
      final recent = Float32List.sublistView(_buffer, 0, _total - _offset);
      final widened = widen([speech], recent);
      texts.add(
        transcribePieces(widened, (samples) => _decode(_whisper, samples)),
      );
      _forget(speech.end);
    }
    return texts;
  }

  /// Appends [samples] to the recent audio, dropping what is over a minute.
  void _keep(Float32List samples) {
    final held = _total - _offset;
    if (held + samples.length > _buffer.length) {
      final grown = Float32List((held + samples.length) * 2)
        ..setRange(0, held, _buffer);
      _buffer = grown;
    }
    _buffer.setRange(held, held + samples.length, samples);
    _total += samples.length;
    final over = _total - _offset - _keptSamples;
    if (over > 0) _forget(over);
  }

  /// Drops the first [count] samples held: a phrase never reaches back past
  /// the end of the one before.
  void _forget(int count) {
    final held = _total - _offset;
    final drop = count.clamp(0, held);
    _buffer.setRange(0, held - drop, _buffer, drop);
    _offset += drop;
  }
}

/// Messages between the dictation and its isolate.
class _Ready {
  const _Ready(this.requests);
  final SendPort requests;
}

class _Texts {
  const _Texts(this.texts);
  final List<String> texts;
}

class _Failed {
  const _Failed(this.error);
  final TranscribeError error;
}

class _Flush {
  const _Flush();
}

class _Free {
  const _Free();
}

class _Freed {
  const _Freed();
}
