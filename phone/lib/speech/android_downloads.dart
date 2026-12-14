// Source: Idea to Repo, lib/speech/android_downloads.dart (commit f6dc56b). Changed for App Factory.
// Android's DownloadManager behind the 'app_factory/downloads' channel
// (SystemDownloads.kt). Used for the speech model on Android only.
import 'package:flutter/services.dart';

import 'model_download.dart';

class AndroidDownloads implements SystemDownloads {
  const AndroidDownloads();

  static const _channel = MethodChannel('app_factory/downloads');

  @override
  Future<String> directory() async {
    final dir = await _channel.invokeMethod<String>('directory');
    if (dir == null) throw StateError('No storage for downloads.');
    return dir;
  }

  @override
  Future<int> enqueue({
    required String url,
    required String path,
    required String title,
  }) async => (await _channel.invokeMethod<int>('enqueue', {
    'url': url,
    'path': path,
    'title': title,
  }))!;

  @override
  Future<Map<int, DownloadStatus>> query(List<int> ids) async {
    final rows =
        await _channel.invokeListMethod<Map<Object?, Object?>>('query', {
          'ids': ids,
        }) ??
        const [];
    return {
      for (final row in rows)
        row['id']! as int: DownloadStatus(
          state: switch (row['status']) {
            2 => DownloadState.running,
            4 => DownloadState.paused,
            8 => DownloadState.successful,
            16 => DownloadState.failed,
            _ => DownloadState.pending,
          },
          bytes: row['bytes'] as int? ?? 0,
          total: row['total'] as int? ?? -1,
          reason: row['reason'] as int? ?? 0,
          path: row['path'] as String?,
        ),
    };
  }

  @override
  Future<void> remove(List<int> ids) =>
      _channel.invokeMethod<void>('remove', {'ids': ids});

  @override
  Future<bool> isMetered() async =>
      await _channel.invokeMethod<bool>('metered') ?? false;
}
