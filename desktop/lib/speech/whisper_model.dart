// Source: Idea to Repo, lib/speech/whisper_model.dart (commit f6dc56b). Changed for App Factory.
// M53 M1: ported to the desktop from App Factory's phone/lib/speech/whisper_model.dart (itself from Idea to Repo).
// The speech model, downloaded on first use (owner's choice, 2026-11-20:
// keeps the APK small). Pure Dart (no Flutter) so tool/fetch_whisper.dart
// can use it too.
// M53 (desktop): the SHA-256 is computed by coreutils' `sha256sum` (a fixed
// command, the file path as its one argument), so the desktop needs no
// `crypto` package; a download is hashed after it is written.
//
// Every file comes from a commit-pinned URL (immutable) and is kept only after
// its size and SHA-256 match the pin: a bad VAD file makes sherpa-onnx exit
// the app from C++. A `.complete` marker, written last, lists the pins it was
// downloaded for; without it, or for different pins, the model is not ready.
import 'dart:async';
import 'dart:io';

/// One pinned model file.
class ModelFile {
  const ModelFile({
    required this.name,
    required this.url,
    required this.sha256,
    required this.size,
  });

  final String name;
  final String url;
  final String sha256;
  final int size;
}

const _whisperSmall =
    'https://huggingface.co/csukuangfj/sherpa-onnx-whisper-small/resolve/'
    '8f3c18b358db4d1f2fc1eae49d75cd20989e4309/';

/// Whisper small (multilingual, int8) and Silero VAD v4. Encoder/decoder
/// hashes from the Hugging Face LFS listing, tokens hashed after download
/// (2026-11-20); the VAD pinned the same way.
const whisperSmallFiles = [
  ModelFile(
    name: 'small-encoder.int8.onnx',
    url: '${_whisperSmall}small-encoder.int8.onnx',
    sha256: '4cbe7b22fa9026b843b60a68640c747de05bafb1a11b57edc0e66c232d9f33a9',
    size: 112442483,
  ),
  ModelFile(
    name: 'small-decoder.int8.onnx',
    url: '${_whisperSmall}small-decoder.int8.onnx',
    sha256: 'acad50b5c782696e91b55914cc5ab4f756f1532f76e22aa6fc615f39fb69a8ee',
    size: 262226114,
  ),
  ModelFile(
    name: 'small-tokens.txt',
    url: '${_whisperSmall}small-tokens.txt',
    sha256: 'b34b360dbb493e781e479794586d661700670d65564001f23024971d1f2fa126',
    size: 816730,
  ),
  ModelFile(
    name: 'silero_vad.onnx',
    url:
        'https://huggingface.co/csukuangfj/vad/resolve/'
        'fba88cd2e921609e7675c3aaf51e0b9b295da4bc/silero_vad.onnx',
    sha256: 'a35ebf52fd3ce5f1469b2a36158dba761bc47b973ea3382b3186ca15b1f5af28',
    size: 1807522,
  ),
];

/// Downloading failed; [message] is safe to show.
class ModelDownloadError implements Exception {
  ModelDownloadError(this.message);
  final String message;

  @override
  String toString() => 'ModelDownloadError: $message';
}

class WhisperModel {
  WhisperModel({required this.directory, this.files = whisperSmallFiles});

  static const _marker = '.complete';

  /// Where the files are kept, e.g. `<application support>/whisper`.
  final Directory directory;
  final List<ModelFile> files;

  /// Total download size in bytes.
  int get totalBytes => files.fold(0, (sum, f) => sum + f.size);

  String path(String name) => '${directory.path}/$name';

  String get _pinList => files.map((f) => '${f.name} ${f.sha256}').join('\n');

  /// All files are downloaded, checked, and still the right size.
  Future<bool> isReady() async {
    final marker = File(path(_marker));
    if (!await marker.exists() || await marker.readAsString() != _pinList) {
      return false;
    }
    for (final f in files) {
      final file = File(path(f.name));
      if (!await file.exists() || await file.length() != f.size) return false;
    }
    return true;
  }

  /// [f] is in place: checked when it was put there, and still its size.
  Future<bool> hasFile(ModelFile f) async {
    final file = File(path(f.name));
    return await file.exists() && await file.length() == f.size;
  }

  /// Whether [file] is [f]: its size and SHA-256 (hashed off the UI
  /// isolate: the decoder is 262 MB).
  Future<bool> matches(File file, ModelFile f) async {
    if (!await file.exists() || await file.length() != f.size) return false;
    return await fileSha256(file.path) == f.sha256;
  }

  /// Every file is in place: marks the model ready (the marker, written
  /// last).
  Future<void> markReady() => File(path(_marker)).writeAsString(_pinList);

  /// The name a saved copy of the model gets.
  static const savedName = 'app-factory-speech-model.zip';

  /// Takes in the files opened from a saved copy, each next to its place
  /// as `<name><suffix>`: each is kept only when its size and SHA-256 match
  /// the pin, then the model is marked ready. Files already in place stay.
  /// Throws a [ModelDownloadError] the user can read; whatever came in is
  /// gone then.
  Future<void> adopt(String suffix) async {
    // Every file kept is checked, so a model ready before stays ready.
    final wasReady = await isReady();
    final marker = File(path(_marker));
    if (await marker.exists()) await marker.delete();
    try {
      for (final f in files) {
        final file = File('${path(f.name)}$suffix');
        if (!await file.exists()) {
          if (await hasFile(f)) continue;
          throw ModelDownloadError(
            'That file is not the speech model saved by this app '
            '(${f.name} is missing).',
          );
        }
        if (!await matches(file, f)) {
          throw ModelDownloadError(
            '${f.name} in that file did not match its checksum; '
            'it was not kept.',
          );
        }
        await file.rename(path(f.name));
      }
    } on Object {
      if (wasReady) await markReady();
      rethrow;
    } finally {
      for (final f in files) {
        final left = File('${path(f.name)}$suffix');
        if (await left.exists()) await left.delete();
      }
    }
    await markReady();
  }

  /// Downloads what is missing, reporting progress from 0.0 to 1.0.
  /// Files already checked are kept, so a retry continues where it failed.
  Future<void> ensureDownloaded({
    void Function(double progress)? onProgress,
  }) async {
    if (await isReady()) {
      onProgress?.call(1.0);
      return;
    }
    await directory.create(recursive: true);
    final marker = File(path(_marker));
    if (await marker.exists()) await marker.delete();

    var done = 0;
    final total = totalBytes;
    onProgress?.call(0.0);
    final client = HttpClient()
      ..connectionTimeout = const Duration(seconds: 20);
    try {
      for (final f in files) {
        final file = File(path(f.name));
        if (await file.exists() && await file.length() == f.size) {
          done += f.size;
          onProgress?.call(done / total);
          continue;
        }
        await _download(client, f, (received) {
          onProgress?.call((done + received) / total);
        });
        done += f.size;
      }
    } finally {
      client.close(force: true);
    }
    await markReady();
    onProgress?.call(1.0);
  }

  Future<void> _download(
    HttpClient client,
    ModelFile f,
    void Function(int received) onReceived,
  ) async {
    final part = File('${path(f.name)}.part');
    var received = 0;
    try {
      final HttpClientResponse response;
      try {
        response = await (await client.getUrl(Uri.parse(f.url))).close();
      } on SocketException {
        throw ModelDownloadError(
          'Could not reach the download server. Check the internet connection.',
        );
      } on HandshakeException {
        throw ModelDownloadError('A secure connection could not be made.');
      }
      if (response.statusCode != 200) {
        await response.drain<void>();
        throw ModelDownloadError(
          'Downloading ${f.name} failed (HTTP ${response.statusCode}).',
        );
      }
      final out = part.openWrite();
      try {
        await for (final chunk in response) {
          out.add(chunk);
          received += chunk.length;
          if (received > f.size) {
            throw ModelDownloadError('${f.name} is larger than expected.');
          }
          onReceived(received);
        }
      } on FileSystemException {
        throw ModelDownloadError(
          'Could not save ${f.name}. Is there enough free storage?',
        );
      } on SocketException {
        throw ModelDownloadError(
          'The download of ${f.name} was interrupted. Please try again.',
        );
      } finally {
        await out.close();
      }
      if (received != f.size || await fileSha256(part.path) != f.sha256) {
        throw ModelDownloadError(
          '${f.name} did not match its checksum; it was not kept.',
        );
      }
      await part.rename(path(f.name));
    } finally {
      if (await part.exists()) await part.delete();
    }
  }
}

/// The SHA-256 of the file at [path], lower-case hex, by `sha256sum` (in
/// coreutils on every Ubuntu); null when it cannot be run.
Future<String?> fileSha256(String path) async {
  try {
    final r = await Process.run('sha256sum', ['--', path]);
    if (r.exitCode != 0) return null;
    return '${r.stdout}'.split(' ').first.trim().toLowerCase();
  } on ProcessException {
    return null;
  }
}
