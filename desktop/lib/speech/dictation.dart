// Source: Idea to Repo, lib/speech/dictation.dart (commit f6dc56b). Changed for App Factory.
// M53 M1: ported to the desktop from App Factory's phone/lib/speech/dictation.dart (itself from Idea to Repo).
// Live dictation: the words appear a phrase at a time while the user speaks.
//
// A [Dictation] listens to the microphone's samples from the moment it is
// made and hands them, in order, to one [PhraseEngine]: Silero VAD finds where
// each phrase ends, and Whisper, loaded once for the whole dictation,
// transcribes it (whisper.dart). Audio heard while the engine is still loading
// waits in memory. When the audio ends (Stop), the engine transcribes what is
// left and the phrases end. [Dictation.cancel] drops everything not yet shown.
import 'dart:async';
import 'dart:collection';
import 'dart:typed_data';

import 'transcript_check.dart';
import 'whisper.dart' show TranscribeError, nothingHeard;

/// The speech finder and Whisper, loaded once for one dictation.
abstract interface class PhraseEngine {
  /// Takes the next [samples] (16 kHz mono); returns the raw text of each
  /// phrase they finish, in order.
  Future<List<String>> accept(Float32List samples);

  /// The audio has ended: the raw text of each phrase still open.
  Future<List<String>> flush();

  /// Frees the model; the engine is not used again.
  Future<void> free();
}

/// What a screen holds while the user dictates.
abstract interface class LiveDictation {
  /// Each phrase's words, in order, as Whisper finishes them. An error
  /// (a [TranscribeError], a failed unpack) ends the dictation. The stream
  /// ends after the last phrase once the audio ends, or at once on [cancel].
  Stream<String> get phrases;

  /// Back or leaving the app: nothing more is transcribed or shown, and the
  /// model is freed.
  Future<void> cancel();
}

/// Said when the microphone gave nothing but zeros: not quiet, silent.
const micSilent =
    'The microphone gave only silence. Is another app or a Bluetooth '
    'headset using it?';

/// The words of one phrase, or null when it has none (a cough, a marker).
/// A decoding loop throws a [TranscribeError].
String? phraseWords(String raw) {
  try {
    return checkedTranscript(raw);
  } on TranscribeError catch (error) {
    if (error.message == nothingHeard) return null;
    rethrow;
  }
}

class Dictation implements LiveDictation {
  /// Listens to [audio] at once (the microphone drops what is not heard).
  Dictation(Stream<Float32List> audio) {
    _audio = audio.listen(
      (samples) {
        _heardAudio = true;
        if (!_heardSound) _heardSound = samples.any((x) => x != 0);
        _queue.add(samples);
        _wake();
      },
      onError: (Object error) {
        _audioError = error;
        _wake();
      },
      onDone: () {
        if (_heardAudio && !_heardSound) {
          _audioError = TranscribeError(micSilent);
        }
        _audioEnded = true;
        _wake();
      },
    );
  }

  late final StreamSubscription<Float32List> _audio;

  /// Any sample not exactly zero: a real microphone always has some noise.
  var _heardSound = false;
  var _heardAudio = false;
  final _phrases = StreamController<String>();
  final _queue = Queue<Float32List>();
  var _audioEnded = false;
  Object? _audioError;
  var _cancelled = false;
  Completer<void>? _waiting;

  @override
  Stream<String> get phrases => _phrases.stream;

  /// True once cancelled: nothing more is transcribed.
  bool get isCancelled => _cancelled;

  /// Feeds the audio to [engine] until it ends (then the last phrase is
  /// transcribed) or the dictation is cancelled. Throws what the engine or
  /// the microphone threw; the caller then frees [engine] and calls [fail].
  Future<void> run(PhraseEngine engine) async {
    while (!_cancelled) {
      if (_audioError case final error?) throw error;
      if (_queue.isNotEmpty) {
        _show(await engine.accept(_queue.removeFirst()));
      } else if (_audioEnded) {
        _show(await engine.flush());
        await _close();
        return;
      } else {
        final waiting = _waiting = Completer<void>();
        await waiting.future;
      }
    }
  }

  /// The dictation failed: [error] is said on [phrases], which then end.
  void fail(Object error) {
    if (!_cancelled && !_phrases.isClosed) _phrases.addError(error);
    _stop();
    unawaited(_close());
  }

  @override
  Future<void> cancel() async {
    _stop();
    await _close();
  }

  void _show(List<String> texts) {
    for (final raw in texts) {
      if (_cancelled) return;
      if (phraseWords(raw) case final words?) _phrases.add(words);
    }
  }

  void _stop() {
    _cancelled = true;
    _queue.clear();
    unawaited(_audio.cancel());
    _wake();
  }

  void _wake() {
    final waiting = _waiting;
    _waiting = null;
    if (waiting != null && !waiting.isCompleted) waiting.complete();
  }

  Future<void> _close() async {
    if (!_phrases.isClosed) await _phrases.close();
  }
}
