// The engine banner (D7, D12): on every screen, from `GET /info`. Scripted: "Scripted — no
// model, no cost". Live: which model server ("Live — OpenRouter", "Live — local server",
// "Live — custom server"; ADR-004 10.10; "Live — Anthropic", "Live — OpenAI"; ADR-008).
// Re-read when [refresh] fires (a settings change).
//
// M27 (Jan, 11 December; overrides M26 U1's "the banner stays above the ribbon"): no bar
// across the window any more. [EngineModeScope] sits above the app's navigator and reads
// `/info`; every ribbon shows the same words as a [ModeChip], the first item on its right.
// M37 S1: the ribbon is retired; the mode is a cloud icon with the words in its tooltip.
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';

const scriptedText = 'Scripted — no model, no cost';

/// Fires when the model server settings change, so the banner re-reads `/info`.
class InfoRefresh extends ChangeNotifier {
  void changed() => notifyListeners();
}

/// Reads the engine's mode for every screen below it (the ribbon's [ModeChip]).
class EngineModeScope extends StatefulWidget {
  const EngineModeScope({super.key, required this.client, this.refresh, required this.child});

  final EngineClient client;
  final Listenable? refresh;
  final Widget child;

  /// The engine's answer to `/info`; null before it answered or without a scope.
  static EngineInfo? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<_EngineMode>()?.info;

  @override
  State<EngineModeScope> createState() => _EngineModeScopeState();
}

class _EngineMode extends InheritedWidget {
  const _EngineMode({required this.info, required super.child});

  final EngineInfo? info;

  @override
  bool updateShouldNotify(_EngineMode old) => info != old.info;
}

class _EngineModeScopeState extends State<EngineModeScope> {
  EngineInfo? _info;

  @override
  void initState() {
    super.initState();
    widget.refresh?.addListener(_fetch);
    _fetch();
  }

  @override
  void dispose() {
    widget.refresh?.removeListener(_fetch);
    super.dispose();
  }

  @override
  void didUpdateWidget(EngineModeScope old) {
    super.didUpdateWidget(old);
    if (old.refresh != widget.refresh) {
      old.refresh?.removeListener(_fetch);
      widget.refresh?.addListener(_fetch);
    }
    if (old.client != widget.client) {
      _info = null;
      _fetch();
    }
  }

  Future<void> _fetch() async {
    final client = widget.client;
    try {
      final info = await client.info();
      if (mounted && client == widget.client) setState(() => _info = info);
    } on Object {
      // No answer: the screens show the connection error themselves.
    }
  }

  @override
  Widget build(BuildContext context) => _EngineMode(info: _info, child: widget.child);
}

/// M37 S1: the engine's mode as a cloud icon alone, its words ("Live — local server",
/// "Scripted — no model, no cost") in its tooltip. Live: a cloud in the glass's cyan;
/// scripted (no model): a struck-out cloud in amber; no answer from `/info` yet: an
/// outlined cloud, faint (as without an [EngineModeScope]). The name and the keys are the
/// M27 chip's.
///
/// M49 C1 (Jan): with [onPressed] the cloud is also the Refresh button (key
/// `ribbon-refresh`): a click refreshes the connection; the tooltip says so under the words.
class ModeChip extends StatelessWidget {
  const ModeChip({super.key, this.onPressed});

  /// Refresh the connection; null: the cloud only shows the state.
  final VoidCallback? onPressed;

  /// The tooltip's second line when the cloud refreshes.
  static const refreshLine = 'Click to refresh the connection';

  static const liveColor = Color(0xFF38C6E0);
  static const scriptedColor = Color(0xFFFFC857);
  static const waitingText = 'The engine has not answered yet';

  @override
  Widget build(BuildContext context) {
    final info = EngineModeScope.maybeOf(context);
    final text = info?.bannerText;
    final (String key, IconData icon, Color color, String words) = switch (info) {
      null || EngineInfo(bannerText: null) =>
        ('mode-chip-waiting', Icons.cloud_queue, const Color(0x80FFFFFF), waitingText),
      EngineInfo(isScripted: true) => ('mode-chip-scripted', Icons.cloud_off_outlined, scriptedColor, text!),
      _ => ('mode-chip-live', Icons.cloud, liveColor, text!),
    };
    final cloud = Icon(icon, size: 24, color: color);
    final tap = onPressed;
    return KeyedSubtree(
      key: Key(key),
      child: Tooltip(
        key: const Key('mode-chip'),
        message: tap == null ? words : '$words\n$refreshLine',
        child: tap == null
            ? SizedBox.square(dimension: 40, child: Center(child: cloud))
            : IconButton(key: const Key('ribbon-refresh'), onPressed: tap, icon: cloud),
      ),
    );
  }
}
