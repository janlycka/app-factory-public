// Source: Idea to Repo, lib/speech/mic.dart (commit f6dc56b). Changed for App Factory.
// The microphone for live dictation: `record`'s streaming mode, 16 kHz mono
// 16-bit PCM, straight to memory. Nothing is written to disk.
//
// record 7.1.2 on Android: the stream is broadcast and drops chunks nobody
// listens to, so the caller listens at once; stop() closes it.
//
// Always the phone's own microphone. By default record routes to a
// connected Bluetooth headset's call mic and tries to open its voice link
// (SCO); when that link never comes up (a headset busy elsewhere, as
// happens with some Bluetooth headsets), Android hands over nothing but
// zeros and Whisper hears silence. The phone is in hand when the mic is
// pressed, so its own mic is what is meant.
import 'dart:typed_data';

import 'package:record/record.dart';

/// The rate of the samples the microphone gives: Whisper's 16 kHz.
const micSampleRate = 16000;

/// [bytes] of little-endian signed 16-bit PCM as samples from -1.0 to 1.0.
Float32List pcm16Samples(Uint8List bytes) {
  if (bytes.length.isOdd) {
    throw ArgumentError.value(bytes.length, 'bytes', 'is not whole samples');
  }
  final data = ByteData.sublistView(bytes);
  final samples = Float32List(bytes.length ~/ 2);
  for (var i = 0; i < samples.length; i++) {
    samples[i] = data.getInt16(i * 2, Endian.little) / 32768.0;
  }
  return samples;
}

/// What live dictation needs from the microphone.
abstract interface class Microphone {
  /// Whether the app may use the microphone; asks the user the first time.
  Future<bool> hasPermission();

  /// Starts listening: 16 kHz mono samples until [stop]. Listen to the
  /// stream at once; what is not listened to is lost.
  Future<Stream<Float32List>> start();

  /// Stops listening; the stream then ends.
  Future<void> stop();

  Future<void> dispose();
}

/// [Microphone] on `record` 7.1.2.
class RecordMicrophone implements Microphone {
  final _recorder = AudioRecorder();

  @override
  Future<bool> hasPermission() => _recorder.hasPermission();

  @override
  Future<Stream<Float32List>> start() async {
    final bytes = await _recorder.startStream(
      RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: micSampleRate,
        numChannels: 1,
        device: await _builtIn(),
        androidConfig: const AndroidRecordConfig(manageBluetooth: false),
      ),
    );
    return bytes.map(pcm16Samples);
  }

  /// The phone's own microphone; null (the system's choice) if none is
  /// listed or listing fails.
  Future<InputDevice?> _builtIn() async {
    try {
      final devices = await _recorder.listInputDevices();
      return devices
          .where((d) => d.type == InputDeviceType.builtIn)
          .firstOrNull;
    } catch (_) {
      return null;
    }
  }

  @override
  Future<void> stop() async {
    await _recorder.stop();
  }

  @override
  Future<void> dispose() => _recorder.dispose();
}
