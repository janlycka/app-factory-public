// Source: Idea to Repo, lib/speech/model_files.dart (commit f6dc56b). Changed for App Factory.
// The speech model saved to a file the user picks (one zip, e.g. in
// Downloads, so it outlives the app) and opened from one instead of
// downloading it again. Android's file picker behind the
// 'app_factory/model_files' channel (ModelFiles.kt); the files that
// come in are checked by WhisperModel.adopt before they are used.
import 'package:flutter/services.dart';

import 'whisper_model.dart';

/// Where the model can be saved to and opened from.
abstract interface class ModelFileStore {
  /// Asks where to save, then writes [names] (in [directory]) into one file
  /// called [fileName]. False when the user cancelled.
  Future<bool> save({
    required String directory,
    required List<String> names,
    required String fileName,
    required int total,
    void Function(double progress)? onProgress,
  });

  /// Asks for a file saved by [save], and writes those of [names] it holds
  /// into [directory] as `<name><suffix>`. The names it held; null when the
  /// user cancelled.
  Future<List<String>?> open({
    required String directory,
    required List<String> names,
    required String suffix,
    required int total,
    void Function(double progress)? onProgress,
  });
}

class AndroidModelFiles implements ModelFileStore {
  AndroidModelFiles() {
    _channel.setMethodCallHandler((call) async {
      if (call.method == 'progress' && call.arguments is num) {
        _onProgress?.call((call.arguments as num).toDouble());
      }
    });
  }

  static const _channel = MethodChannel('app_factory/model_files');

  void Function(double progress)? _onProgress;

  @override
  Future<bool> save({
    required String directory,
    required List<String> names,
    required String fileName,
    required int total,
    void Function(double progress)? onProgress,
  }) => _with(
    onProgress,
    () async =>
        await _channel.invokeMethod<bool>('save', {
          'directory': directory,
          'names': names,
          'fileName': fileName,
          'total': total,
        }) ??
        false,
  );

  @override
  Future<List<String>?> open({
    required String directory,
    required List<String> names,
    required String suffix,
    required int total,
    void Function(double progress)? onProgress,
  }) => _with(
    onProgress,
    () => _channel.invokeListMethod<String>('open', {
      'directory': directory,
      'names': names,
      'suffix': suffix,
      'total': total,
    }),
  );

  Future<T> _with<T>(
    void Function(double progress)? onProgress,
    Future<T> Function() work,
  ) async {
    _onProgress = onProgress;
    try {
      return await work();
    } on PlatformException catch (e) {
      throw ModelDownloadError(e.message ?? e.code);
    } finally {
      _onProgress = null;
    }
  }
}
