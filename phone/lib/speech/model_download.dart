// Source: Idea to Repo, lib/speech/model_download.dart (commit f6dc56b).
// The speech model's download on Android: handed to the system's
// DownloadManager, so it goes on when the app is left, frozen or ended, and
// after a reboot; the system retries and resumes broken downloads itself,
// shows a notification, and runs the files at the same time.
//
// The app's part: enqueue the missing files, read their progress while the
// app is open, and check each finished file's size and SHA-256 before it is
// kept (a bad one is deleted and fetched again). The download ids are kept
// in a small file next to the model, so files that finished while the app
// was away are checked at the next start.
//
// The files download into the app's own folder on the phone's storage
// (Android/data/<app>/files/whisper: no permission needed, removed with the
// app), as `<name>.download`; once checked they are renamed to `<name>`, so
// only checked files ever carry a model file's name. The model is ready once
// all four are there and the marker is written (WhisperModel).
//
// Pure Dart: the system is behind [SystemDownloads] (a method channel in the
// app, a fake in tests).
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'whisper_model.dart';

enum DownloadState { pending, running, paused, successful, failed }

/// One download as the system reports it.
class DownloadStatus {
  const DownloadStatus({
    required this.state,
    this.bytes = 0,
    this.total = -1,
    this.reason = 0,
    this.path,
  });

  final DownloadState state;

  /// Bytes so far, and the file's size (-1 while unknown).
  final int bytes;
  final int total;

  /// Why it failed or is paused (DownloadManager's COLUMN_REASON).
  final int reason;

  /// Where the file is, once known (the system may change the name).
  final String? path;
}

/// The system's download service (Android's DownloadManager).
abstract interface class SystemDownloads {
  /// The folder downloads go into; [enqueue]'s paths are relative to it.
  Future<String> directory();

  /// Starts downloading [url] into [path] (under [directory]), with [title]
  /// in the notification. Returns the download's id.
  Future<int> enqueue({
    required String url,
    required String path,
    required String title,
  });

  /// The downloads with these ids that the system still knows.
  Future<Map<int, DownloadStatus>> query(List<int> ids);

  /// Forgets these downloads (a running one stops; its file is deleted).
  Future<void> remove(List<int> ids);

  /// The phone is on a metered connection (mobile data) right now.
  Future<bool> isMetered();
}

class ModelDownloads {
  ModelDownloads({
    required this.model,
    required this.system,
    this.poll = const Duration(seconds: 1),
    String Function()? title,
  }) : _title = title ?? (() => 'Speech model');

  final WhisperModel model;
  final SystemDownloads system;

  /// How often the progress is read while [download] waits.
  final Duration poll;
  final String Function() _title;

  /// A finished file that fails its check is fetched again this many times
  /// in one [download].
  static const retries = 2;

  /// One step at a time, so a check at start and a running download never
  /// handle the same finished file twice.
  Future<void> _previous = Future.value();

  File get _idsFile => File(model.path('.downloads.json'));

  File _partial(ModelFile f) => File('${model.path(f.name)}.download');

  /// Checks files finished meanwhile (e.g. while the app was away), keeps
  /// the good ones; true when the model is ready. Enqueues nothing.
  Future<bool> check() async => (await _serial(() => _step())).ready;

  /// Enqueues the files that are missing and not yet on their way.
  Future<void> start() => _serial(() => _step(enqueue: true));

  /// Some files are in the system's queue (perhaps from an earlier start).
  Future<bool> isDownloading() async {
    final ids = await _loadIds();
    if (ids.isEmpty) return false;
    return (await system.query(ids.values.toList())).isNotEmpty;
  }

  /// Stops the files still on their way (the model came from elsewhere).
  Future<void> cancel() => _serial(() async {
    final ids = await _loadIds();
    if (ids.isNotEmpty) await system.remove(ids.values.toList());
    await _saveIds({});
    for (final f in model.files) {
      final partial = _partial(f);
      if (await partial.exists()) await partial.delete();
    }
  });

  Future<bool> isMetered() => system.isMetered();

  /// Enqueues what is missing and waits until every file is checked,
  /// reporting [onProgress] from 0.0 to 1.0. Throws a [ModelDownloadError]
  /// the user can read when a file fails (the others go on).
  Future<void> download({void Function(double progress)? onProgress}) async {
    final tries = <String, int>{};
    while (true) {
      final step = await _serial(() => _step(enqueue: true, tries: tries));
      onProgress?.call(step.progress);
      if (step.ready) return;
      if (step.error case final error?) throw ModelDownloadError(error);
      await Future<void>.delayed(poll);
    }
  }

  Future<T> _serial<T>(Future<T> Function() work) {
    final result = _previous.then((_) => work());
    _previous = result.then<void>((_) {}, onError: (_) {});
    return result;
  }

  Future<({bool ready, double progress, String? error})> _step({
    bool enqueue = false,
    Map<String, int>? tries,
  }) async {
    if (await model.isReady()) return (ready: true, progress: 1.0, error: null);
    await model.directory.create(recursive: true);
    final ids = await _loadIds();
    final statuses = ids.isEmpty
        ? const <int, DownloadStatus>{}
        : await system.query(ids.values.toList());
    var done = 0;
    String? error;
    for (final f in model.files) {
      final id = ids[f.name];
      if (await model.hasFile(f)) {
        if (id != null) {
          ids.remove(f.name);
          await system.remove([id]);
        }
        done += f.size;
        continue;
      }
      final status = id == null ? null : statuses[id];
      if (id != null && status == null) {
        // Gone from the system's list (cancelled in the notification):
        // fetched again by the next download, not by a check.
        ids.remove(f.name);
      } else if (id != null && status != null) {
        switch (status.state) {
          case DownloadState.successful:
            final file = status.path == null ? _partial(f) : File(status.path!);
            final good = await model.matches(file, f);
            if (good) await file.rename(model.path(f.name));
            if (!good && await file.exists()) await file.delete();
            ids.remove(f.name);
            await system.remove([id]);
            if (good) {
              done += f.size;
              continue;
            }
            if (tries != null) {
              final n = tries[f.name] = (tries[f.name] ?? 0) + 1;
              if (n > retries) {
                error ??=
                    '${f.name} did not match its checksum; '
                    'it was not kept.';
                continue;
              }
            }
          case DownloadState.failed:
            ids.remove(f.name);
            await system.remove([id]);
            error ??= _failure(f.name, status.reason);
            continue;
          case DownloadState.pending ||
              DownloadState.running ||
              DownloadState.paused:
            done += status.bytes.clamp(0, f.size);
            continue;
        }
      }
      if (enqueue && error == null) {
        final partial = _partial(f);
        if (await partial.exists()) await partial.delete();
        ids[f.name] = await system.enqueue(
          url: f.url,
          path: await _relative(partial.path),
          title: _title(),
        );
      }
    }
    await _saveIds(ids);
    if (done == model.totalBytes) {
      var all = true;
      for (final f in model.files) {
        all = all && await model.hasFile(f);
      }
      if (all) {
        await model.markReady();
        return (ready: true, progress: 1.0, error: null);
      }
    }
    return (
      ready: false,
      progress: model.totalBytes == 0 ? 0.0 : done / model.totalBytes,
      error: error,
    );
  }

  /// Why DownloadManager gave up, in words.
  static String _failure(String name, int reason) => switch (reason) {
    1006 => 'Not enough free storage for the speech model.',
    1007 => 'The phone storage for the speech model is not available.',
    >= 400 && < 600 => 'Downloading $name failed (HTTP $reason).',
    _ =>
      'Downloading $name failed. Check the internet connection and try '
          'again.',
  };

  /// [path] relative to the system's download folder.
  Future<String> _relative(String path) async {
    var base = await system.directory();
    if (!base.endsWith('/')) base = '$base/';
    if (!path.startsWith(base)) {
      throw ModelDownloadError('The speech model has no place to download.');
    }
    return path.substring(base.length);
  }

  Future<Map<String, int>> _loadIds() async {
    try {
      final json = jsonDecode(await _idsFile.readAsString());
      return {
        for (final MapEntry(:key, :value) in (json as Map).entries)
          if (value is int) key as String: value,
      };
    } on Object {
      return {};
    }
  }

  Future<void> _saveIds(Map<String, int> ids) async {
    if (ids.isEmpty) {
      if (await _idsFile.exists()) await _idsFile.delete();
      return;
    }
    final tmp = File('${_idsFile.path}.tmp');
    await tmp.writeAsString(jsonEncode(ids));
    await tmp.rename(_idsFile.path);
  }
}
