// M55 D1: the mic's state machine, taken out of the new idea page so the
// idea details page dictates in place with the same rules: tap to start and
// tap again to stop, or hold to talk; the words go into one text field.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../speech/speech_input.dart';
import '../speech/speech_setup.dart';
import 'mic_button.dart';

/// Dictation into [text]. Listeners hear every change (the mic's state, the
/// seconds ticking, the speech model's set-up).
class Dictation extends ChangeNotifier {
  Dictation({
    required this.text,
    SpeechSetup? setup,
    SpeechInput? speech,
    this.onStarted,
    this.onEnded,
  }) : _ownsSetup = setup == null && speech != null,
       setup = setup ?? (speech == null ? null : SpeechSetup(speech)) {
    this.setup?.addListener(notifyListeners);
  }

  final TextEditingController text;

  /// The mic permission and the speech model; null: no dictation.
  final SpeechSetup? setup;
  final bool _ownsSetup;

  /// Called as listening starts, and once it has ended (with what was said
  /// already in [text]).
  final VoidCallback? onStarted;
  final VoidCallback? onEnded;

  static const holdThreshold = Duration(milliseconds: 350);

  var _mic = MicState.idle;
  SpeechSession? _session;
  bool _pressed = false;
  bool _held = false;
  bool _stopWhenStarted = false;
  String? _speechMessage;
  Timer? _holdTimer;
  int _listenSeconds = 0;
  Timer? _listenTicker;
  bool _disposed = false;

  MicState get mic => _mic;
  bool get idle => _mic == MicState.idle;

  /// The composer is grown while the mic is on (and the last words come in).
  bool get grown => _mic != MicState.idle;
  bool get pressed => _pressed;
  bool get held => _held;
  bool get modelReady => setup?.ready ?? false;
  double? get download => setup?.progress;

  /// What the mic or the speech model last said, shown under the mic.
  String? get message => _speechMessage ?? setup?.message;

  /// Checks the mic and the model; done once, as the page comes up.
  Future<void> check() async => setup?.check();

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  /// "Listening 0:34" while listening; "Finishing" while the last words are
  /// written down.
  String get listeningLine {
    if (_mic == MicState.finishing) return 'Finishing';
    final m = _listenSeconds ~/ 60;
    final s = (_listenSeconds % 60).toString().padLeft(2, '0');
    return 'Listening $m:$s';
  }

  String get tooltip => switch (_mic) {
    MicState.idle when download != null => switch (setup?.task) {
      ModelTask.opening => 'Opening the speech model',
      ModelTask.saving => 'Saving the speech model',
      _ => 'Downloading the speech model',
    },
    MicState.idle when !modelReady => 'Download the speech model',
    MicState.idle => 'Speak',
    MicState.listening when _pressed => _held ? 'Release to stop' : 'Listening',
    MicState.listening => 'Stop',
    MicState.finishing => 'Finishing',
  };

  /// The mic pressed: starts (or offers the model), or stops a hands-free
  /// dictation.
  void down(BuildContext context) {
    switch (_mic) {
      case MicState.idle when !modelReady:
        unawaited(setup?.offer(context));
      case MicState.idle:
        setup?.dismissSuccess();
        _holdTimer?.cancel();
        _pressed = true;
        _held = false;
        _stopWhenStarted = false;
        _speechMessage = null;
        _changed();
        _holdTimer = Timer(holdThreshold, () {
          if (!_disposed && _pressed) {
            _held = true;
            _changed();
          }
        });
        unawaited(start());
      case MicState.listening when !_pressed:
        unawaited(stop()); // a tap while listening hands-free
      default:
        break;
    }
  }

  /// The mic released: a hold (push to talk) stops.
  void up() {
    _holdTimer?.cancel();
    if (!_pressed) return;
    final pushToTalk = _held;
    _pressed = false;
    _held = false;
    _changed();
    if (pushToTalk) unawaited(stop());
  }

  Future<void> start() async {
    final speech = setup?.speech;
    if (speech == null || _mic != MicState.idle) return;
    onStarted?.call();
    _listenTicker?.cancel();
    _mic = MicState.listening;
    _listenSeconds = 0;
    _changed();
    _listenTicker = Timer.periodic(const Duration(seconds: 1), (_) {
      _listenSeconds++;
      _changed();
    });
    final SpeechSession session;
    try {
      session = await speech.start();
    } on MicPermissionDenied catch (e) {
      _end(e.message);
      return;
    } catch (e) {
      _end(_speechError(e));
      return;
    }
    if (_disposed) {
      unawaited(session.cancel());
      return;
    }
    _session = session;
    session.phrases.listen(
      _append,
      onError: (Object e) {
        _speechMessage = _speechError(e);
        _changed();
      },
      onDone: () => _end(null),
    );
    if (_stopWhenStarted) {
      _stopWhenStarted = false;
      await session.stop();
    }
  }

  /// Stops listening; the rest of what was said is still transcribed.
  Future<void> stop() async {
    if (_mic != MicState.listening) return;
    _mic = MicState.finishing;
    _changed();
    final session = _session;
    if (session == null) {
      _stopWhenStarted = true;
    } else {
      await session.stop();
    }
  }

  void _end(String? error) {
    _session = null;
    _listenTicker?.cancel();
    _listenTicker = null;
    if (_disposed) return;
    _mic = MicState.idle;
    _pressed = false;
    _held = false;
    if (error != null) _speechMessage = error;
    _changed();
    onEnded?.call();
  }

  void _append(String words) {
    final current = text.text.trimRight();
    final all = current.isEmpty ? words : '$current $words';
    text.value = TextEditingValue(
      text: all,
      selection: TextSelection.collapsed(offset: all.length),
    );
  }

  String _speechError(Object e) => switch (e) {
    TranscribeError(:final message) => message,
    ModelDownloadError(:final message) => message,
    _ => 'Speech failed: $e',
  };

  @override
  void dispose() {
    _disposed = true;
    _holdTimer?.cancel();
    _listenTicker?.cancel();
    unawaited(_session?.cancel());
    setup?.removeListener(notifyListeners);
    if (_ownsSetup) setup?.dispose();
    super.dispose();
  }
}
