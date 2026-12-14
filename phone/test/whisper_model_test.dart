// Source: Idea to Repo, test/whisper_model_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/speech/whisper_model.dart';

void main() {
  late Directory root;
  setUp(() => root = Directory.systemTemp.createTempSync('whisper_model'));
  tearDown(() => root.deleteSync(recursive: true));

  final served = {
    'encoder.onnx': utf8.encode('encoder bytes'),
    'tokens.txt': utf8.encode('a 0\nb 1\n'),
    'vad.onnx': [1, 2, 3, 4],
  };
  final pins = [
    for (final MapEntry(:key, :value) in served.entries)
      ModelFile(
        name: key,
        url: 'https://example.invalid/$key',
        sha256: sha256.convert(value).toString(),
        size: value.length,
      ),
  ];

  test(
    'a model opened from a file is kept only when every file checks out',
    () async {
      final model = WhisperModel(directory: root, files: pins);
      Future<void> opened(Map<String, List<int>> files) async {
        for (final MapEntry(:key, :value) in files.entries) {
          await File('${root.path}/$key.opened').writeAsBytes(value);
        }
      }

      // One file is not what it should be (same size): nothing is used.
      await opened({...served, 'tokens.txt': utf8.encode('x 0\ny 1\n')});
      await expectLater(
        model.adopt('.opened'),
        throwsA(
          isA<ModelDownloadError>().having(
            (e) => e.message,
            'message',
            contains('tokens.txt'),
          ),
        ),
      );
      expect(await model.isReady(), isFalse);
      expect(root.listSync().where((f) => f.path.endsWith('.opened')), isEmpty);

      // A file missing: not the model.
      await opened({...served}..remove('vad.onnx'));
      await expectLater(
        model.adopt('.opened'),
        throwsA(isA<ModelDownloadError>()),
      );
      expect(await model.isReady(), isFalse);

      // All of them: ready, without a download.
      await opened(served);
      await model.adopt('.opened');
      expect(await model.isReady(), isTrue);

      // A bad file later does not undo a model that was ready.
      await opened({
        'vad.onnx': [9, 9, 9, 9],
      });
      await expectLater(
        model.adopt('.opened'),
        throwsA(isA<ModelDownloadError>()),
      );
      expect(await model.isReady(), isTrue);
    },
  );
}
