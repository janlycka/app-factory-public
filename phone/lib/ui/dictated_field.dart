// Source: Idea to Repo, lib/ui/dictated_field.dart (commit f6dc56b).
// A text field with the mic beside it, for short notes: hold to talk, or
// tap to start and tap again to stop; what is said is appended. The same
// handling as the new-idea screen's mic (lib/new_idea/new_idea_screen.dart),
// for a field of its own. Without the speech model, the mic offers it.
// Dictation stops when the app leaves the foreground.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../new_idea/mic_button.dart';
import '../speech/speech_input.dart';
import '../speech/speech_setup.dart';

class DictatedField extends StatefulWidget {
  const DictatedField({
    super.key,
    required this.controller,
    required this.label,
    this.speech,
  });

  final TextEditingController controller;
  final String label;

  /// Null: no mic.
  final SpeechSetup? speech;

  static const micKey = Key('dictated-mic');

  @override
  State<DictatedField> createState() => _DictatedFieldState();
}

class _DictatedFieldState extends State<DictatedField> {
  static const _holdThreshold = Duration(milliseconds: 400);

  var _mic = MicState.idle;
  var _pressed = false;
  var _held = false;
  var _stopWhenStarted = false;
  String? _speechMessage;
  Timer? _holdTimer;
  SpeechSession? _session;
  late final AppLifecycleListener _lifecycle;

  SpeechSetup? get _setup => widget.speech;
  bool get _ready => _setup?.ready == true;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(
      onHide: () => unawaited(_stop()),
      onPause: () => unawaited(_stop()),
    );
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    _holdTimer?.cancel();
    unawaited(_session?.cancel());
    super.dispose();
  }

  void _down(PointerDownEvent _) {
    switch (_mic) {
      case MicState.idle when !_ready:
        unawaited(_setup?.offer(context));
      case MicState.idle:
        _setup?.dismissSuccess();
        _holdTimer?.cancel();
        setState(() {
          _pressed = true;
          _held = false;
          _stopWhenStarted = false;
          _speechMessage = null;
        });
        _holdTimer = Timer(_holdThreshold, () {
          if (mounted && _pressed) setState(() => _held = true);
        });
        unawaited(_start());
      case MicState.listening when !_pressed:
        unawaited(_stop());
      default:
        break;
    }
  }

  void _up(PointerEvent _) {
    _holdTimer?.cancel();
    if (!_pressed) return;
    final pushToTalk = _held;
    setState(() {
      _pressed = false;
      _held = false;
    });
    if (pushToTalk) unawaited(_stop());
  }

  Future<void> _start() async {
    final speech = _setup?.speech;
    if (speech == null || _mic != MicState.idle) return;
    setState(() => _mic = MicState.listening);
    final SpeechSession session;
    try {
      session = await speech.start();
    } on MicPermissionDenied catch (e) {
      _end(e.message);
      return;
    } catch (e) {
      _end('Speech failed: $e');
      return;
    }
    if (!mounted) {
      unawaited(session.cancel());
      return;
    }
    _session = session;
    session.phrases.listen(
      _append,
      onError: (Object e) => _setSpeechMessage('Speech failed: $e'),
      onDone: () => _end(null),
    );
    if (_stopWhenStarted) {
      _stopWhenStarted = false;
      await session.stop();
    }
  }

  Future<void> _stop() async {
    if (_mic != MicState.listening) return;
    if (mounted) setState(() => _mic = MicState.finishing);
    final session = _session;
    if (session == null) {
      _stopWhenStarted = true;
    } else {
      await session.stop();
    }
  }

  void _end(String? error) {
    _session = null;
    if (!mounted) return;
    setState(() {
      _mic = MicState.idle;
      _pressed = false;
      _held = false;
      if (error != null) _speechMessage = error;
    });
  }

  void _append(String words) {
    final current = widget.controller.text.trimRight();
    final text = current.isEmpty ? words : '$current $words';
    widget.controller.value = TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: text.length),
    );
  }

  void _setSpeechMessage(String? text) {
    if (mounted) setState(() => _speechMessage = text);
  }

  @override
  Widget build(BuildContext context) {
    final setup = _setup;
    final field = TextField(
      controller: widget.controller,
      minLines: 1,
      maxLines: 4,
      textCapitalization: TextCapitalization.sentences,
      decoration: InputDecoration(
        labelText: widget.label,
        border: const OutlineInputBorder(),
      ),
    );
    if (setup == null) return field;
    return ListenableBuilder(
      listenable: setup,
      child: field,
      builder: (context, child) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(child: child!),
              const SizedBox(width: 8),
              MicButton(
                key: DictatedField.micKey,
                size: 48,
                state: _mic,
                enabled: _mic == MicState.idle || _mic == MicState.listening,
                greyed: !_ready,
                pressed: _pressed,
                download: setup.progress,
                tooltip: switch (_mic) {
                  MicState.listening => 'Listening: tap or let go to stop',
                  MicState.finishing => 'Writing down the last words',
                  MicState.idle when !_ready => 'Get the speech model',
                  MicState.idle => 'Hold to talk, or tap to start',
                },
                onDown: _down,
                onUp: _up,
              ),
            ],
          ),
          if (_speechMessage ?? setup.message case final message?)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Semantics(
                liveRegion: true,
                child: Text(
                  message,
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ),
            ),
        ],
      ),
    );
  }
}
