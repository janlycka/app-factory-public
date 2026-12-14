// M23 H1 (docs/milestones/M23.criteria.md): an app's icon at the start of its row in Apps
// and in the dashboard's Recent apps: 48 px, a squircle. Without an icon (none drawn yet,
// or it cannot be read): a light-grey squircle with a grey (i) that says when it appears.
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import 'help.dart';

class AppThumb extends StatefulWidget {
  const AppThumb({super.key, required this.client, required this.iconRun, this.size = 48});

  final EngineClient client;

  /// A run of the app with a drawn icon (`icon_run`); null: none yet.
  final String? iconRun;
  final double size;

  @override
  State<AppThumb> createState() => _AppThumbState();
}

class _AppThumbState extends State<AppThumb> {
  Future<Uint8List?>? _bytes;

  @override
  void initState() {
    super.initState();
    _read();
  }

  @override
  void didUpdateWidget(AppThumb old) {
    super.didUpdateWidget(old);
    if (old.iconRun != widget.iconRun || old.client != widget.client) _read();
  }

  void _read() {
    final run = widget.iconRun;
    // A failed read shows the placeholder, like no icon.
    _bytes = run == null ? null : widget.client.icon(run).catchError((Object _) => null);
  }

  ShapeBorder get _shape => RoundedSuperellipseBorder(borderRadius: BorderRadius.circular(widget.size * 0.28));

  Widget _placeholder(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      key: const Key('app-icon-placeholder'),
      width: widget.size,
      height: widget.size,
      decoration: ShapeDecoration(shape: _shape, color: colors.surfaceContainerHighest),
      alignment: Alignment.center,
      child: const HelpTip(HelpTopic.appIcon, size: 20),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bytes = _bytes;
    if (bytes == null) return _placeholder(context);
    return FutureBuilder<Uint8List?>(
      future: bytes,
      builder: (context, snap) {
        final data = snap.data;
        if (data == null) return _placeholder(context);
        return ClipRSuperellipse(
          key: const Key('app-icon'),
          borderRadius: BorderRadius.circular(widget.size * 0.28),
          child: Image.memory(data,
              width: widget.size, height: widget.size, fit: BoxFit.cover, gaplessPlayback: true),
        );
      },
    );
  }
}
