// Source: Idea to Repo, test/dictation_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/speech/dictation.dart';
import 'package:app_factory_phone/speech/whisper.dart';

/// Says "hello" for every chunk that is not all zeros.
class _Engine implements PhraseEngine {
  @override
  Future<List<String>> accept(Float32List samples) async =>
      samples.any((x) => x != 0) ? ['hello'] : [];

  @override
  Future<List<String>> flush() async => [];

  @override
  Future<void> free() async {}
}

Future<(List<String>, Object?)> dictate(List<Float32List> chunks) async {
  final audio = StreamController<Float32List>();
  final dictation = Dictation(audio.stream);
  final words = <String>[];
  Object? error;
  final done = Completer<void>();
  dictation.phrases.listen(
    words.add,
    onError: (Object e) => error = e,
    onDone: done.complete,
  );
  chunks.forEach(audio.add);
  await audio.close();
  try {
    await dictation.run(_Engine());
  } catch (e) {
    dictation.fail(e);
  }
  await done.future;
  return (words, error);
}

void main() {
  test('a microphone that gives only zeros is said, not ignored', () async {
    final (words, error) = await dictate([Float32List(512), Float32List(512)]);
    expect(words, isEmpty);
    expect(error, isA<TranscribeError>());
    expect((error! as TranscribeError).message, micSilent);
  });

  test('real audio, even quiet, is transcribed', () async {
    final (words, error) = await dictate([
      Float32List(512),
      Float32List(512)..[100] = 0.0001,
    ]);
    expect(error, isNull);
    expect(words, ['hello']);
  });

  test('no audio at all (stopped at once) is not an error', () async {
    final (words, error) = await dictate([]);
    expect(error, isNull);
    expect(words, isEmpty);
  });
}
