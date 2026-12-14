// An icon for every built phone app (ADR-021 section 4), on the desktop:
// - [AppIcon]: on a phone app's result approval, in the title's leading slot, the icon at
//   96 px with the model that drew it and its cost (or the engine's line why there is
//   none), and "Draw a new icon", which opens [ImageModelPicker] and asks the engine for a
//   new one (it draws and builds the app once: minutes, with a line saying so);
//   on the app page, only the delivered icon is shown (ADR-022 section 2).
// - [ImageModelPicker]: the model server's image models, a JPEG note beside the ones that
//   sent a JPEG before;
// - [ImageModelSection]: the image model in Settings, saved at once.
// Messages show in place, never as SnackBars (house style).
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/icon_models.dart';
import 'document_dialog.dart';
import 'help.dart';

const iconSize = 96.0;
const drawNewIcon = 'Draw a new icon';
const drawingWords = 'Drawing a new icon and building the app with it. This takes a few '
    'minutes.';
const noModelsWords = 'Your model server offers no image model.';

/// What an icon route's refusal says on screen: the engine's reason as sent.
String iconErrorWords(Object e) {
  if (e is EngineRefused) {
    if (e.statusCode == 422) return 'The model server does not offer that image model.';
    if (e.statusCode == 404 && e.error == 'Not Found') return 'This engine cannot draw icons.';
    if (e.statusCode == 409 || e.statusCode == 404) return e.error;
  }
  return '$e';
}

class AppIcon extends StatefulWidget {
  const AppIcon({
    super.key,
    required this.client,
    required this.runId,
    this.info,
    this.redraw = true,
  });

  final EngineClient client;

  /// The run waiting at its result approval, or the delivered run on the app page.
  final String runId;

  /// The pending payload's `icon`; null when the engine sent none.
  final IconInfo? info;

  /// Whether to show the redraw controls. When false, a missing icon takes no space.
  final bool redraw;

  @override
  State<AppIcon> createState() => _AppIconState();
}

class _AppIconState extends State<AppIcon> {
  late IconInfo? _info = widget.info;
  late Future<Uint8List?> _bytes = _fetch();
  bool _busy = false;
  String? _message;

  /// Review item 5: a new icon from the parent (a reloaded view) replaces the shown one;
  /// the picture is fetched again only when the icon changed.
  @override
  void didUpdateWidget(AppIcon oldWidget) {
    super.didUpdateWidget(oldWidget);
    final now = widget.info, before = oldWidget.info;
    final changed = widget.runId != oldWidget.runId ||
        widget.client != oldWidget.client ||
        widget.redraw != oldWidget.redraw ||
        now?.sha256 != before?.sha256 ||
        now?.drawn != before?.drawn ||
        now?.model != before?.model ||
        now?.line != before?.line ||
        now?.costUsd != before?.costUsd;
    if (!changed) return;
    _info = now;
    _bytes = _fetch();
    _message = null;
  }

  Future<Uint8List?> _fetch() => (!widget.redraw || _info?.drawn == true)
      ? widget.client.icon(widget.runId).then<Uint8List?>((b) => b, onError: (Object _) => null)
      : Future.value(null);

  Future<void> _redraw() async {
    final model = await showDialog<String>(
      context: context,
      builder: (_) => ImageModelPicker(client: widget.client, current: _info?.model),
    );
    if (model == null || !mounted) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      final info = await widget.client.redrawIcon(widget.runId, model: model);
      if (!mounted) return;
      setState(() {
        _info = info;
        _bytes = _fetch();
      });
    } on Object catch (e) {
      if (mounted) setState(() => _message = iconErrorWords(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _picture(ColorScheme colors) => FutureBuilder<Uint8List?>(
        future: _bytes,
        builder: (context, snap) {
          final bytes = snap.data;
          final empty = widget.redraw
              ? SizedBox.square(
                  dimension: iconSize,
                  child: DecoratedBox(
                    key: const Key('app-icon-empty'),
                    decoration: BoxDecoration(
                      border: Border.all(color: colors.outlineVariant),
                      borderRadius: BorderRadius.circular(20),
                    ),
                    child: Icon(Icons.android, color: colors.onSurfaceVariant, size: 40),
                  ),
                )
              : const SizedBox.shrink();
          if (bytes == null || (!widget.redraw && snap.connectionState != ConnectionState.done)) {
            return empty;
          }
          // M23: the same squircle as the Apps list's icons (app_thumb.dart).
          final image = ClipRSuperellipse(
            borderRadius: BorderRadius.circular(iconSize * 0.28),
            child: Image.memory(
              bytes,
              key: const Key('app-icon-image'),
              width: iconSize,
              height: iconSize,
              fit: BoxFit.cover,
              gaplessPlayback: true,
              errorBuilder: (_, _, _) => empty,
            ),
          );
          return widget.redraw
              ? image
              : Padding(padding: const EdgeInsets.only(right: 12), child: image);
        },
      );

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    if (!widget.redraw) return _picture(theme.colorScheme);
    final small = theme.textTheme.bodySmall;
    final info = _info;
    final words = _busy
        ? drawingWords
        : _message ?? info?.line ?? info?.words ?? "The app keeps Flutter's icon.";
    return Row(
      key: const Key('app-icon'),
      mainAxisSize: MainAxisSize.min,
      children: [
        _picture(theme.colorScheme),
        const SizedBox(width: 12),
        Flexible(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (info != null && info.drawn && info.model != null && !_busy)
                Text(info.words,
                    key: const Key('app-icon-model'),
                    style: small,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis),
              if (info == null || !info.drawn || info.model == null || _busy || _message != null
                  || info.line != null)
                Text(words,
                    key: const Key('app-icon-line'),
                    style: small,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis),
              TextButton.icon(
                key: const Key('draw-new-icon'),
                onPressed: _busy ? null : _redraw,
                icon: _busy
                    ? const SizedBox.square(
                        dimension: 14, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.brush_outlined, size: 18),
                label: const Text(drawNewIcon),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// The image-model picker: the server's image models, the current one marked; returns the
/// model picked, or null. Its own state (house style: a dialog owns what it holds).
class ImageModelPicker extends StatefulWidget {
  const ImageModelPicker({super.key, required this.client, this.current});

  final EngineClient client;

  /// The model of the icon the app has now, picked first when the server lists it.
  final String? current;

  @override
  State<ImageModelPicker> createState() => _ImageModelPickerState();
}

class _ImageModelPickerState extends State<ImageModelPicker> {
  IconModels? _models;
  String? _error;
  String? _picked;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final m = await widget.client.iconModels();
      if (!mounted) return;
      setState(() {
        _models = m ?? const IconModels(models: [], answered: false);
        final ids = _models!.models.map((x) => x.id).toSet();
        _picked = ids.contains(_models!.model) ? _models!.model : null;
        _picked ??= ids.contains(widget.current) ? widget.current : null;
        _picked ??= ids.isEmpty ? null : ids.first;
      });
    } on Object catch (e) {
      if (mounted) setState(() => _error = iconErrorWords(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final m = _models;
    final Widget body;
    if (_error != null) {
      body = Text(_error!, key: const Key('picker-error'));
    } else if (m == null) {
      body = const Center(child: CircularProgressIndicator());
    } else if (m.models.isEmpty) {
      body = Text(m.line ?? noModelsWords, key: const Key('picker-empty'));
    } else {
      body = Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (final x in m.models)
            ListTile(
              key: Key('image-model-${x.id}'),
              dense: true,
              selected: x.id == _picked,
              leading: Icon(x.id == _picked ? Icons.check_circle : Icons.circle_outlined),
              title: Text(imageModelLabel(x, defaultModel: m.defaultModel)),
              onTap: () => setState(() => _picked = x.id),
            ),
        ],
      );
    }
    // M27 S3: a DocumentDialog, scrolling only when the list is taller than the window.
    return DocumentDialog(
      title: 'Draw a new icon with',
      width: 480,
      actions: [
        TextButton(
          key: const Key('picker-cancel'),
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        FilledButton(
          key: const Key('picker-draw'),
          onPressed: _picked == null ? null : () => Navigator.of(context).pop(_picked),
          child: const Text('Draw'),
        ),
      ],
      children: [body],
    );
  }
}

/// "Image model" in Settings, beside the builder and light models: the model server's
/// image models; a choice is saved at once. Hidden when the engine has no such route.
class ImageModelSection extends StatefulWidget {
  const ImageModelSection({super.key, required this.client});

  final EngineClient client;

  @override
  State<ImageModelSection> createState() => _ImageModelSectionState();
}

class _ImageModelSectionState extends State<ImageModelSection> {
  IconModels? _models;
  bool _missing = false;
  bool _busy = false;
  String? _message;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final m = await widget.client.iconModels();
      if (!mounted) return;
      setState(() {
        _models = m;
        _missing = m == null;
      });
    } on Object catch (e) {
      if (mounted) setState(() => _message = iconErrorWords(e));
    }
  }

  Future<void> _save(String model) async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      final m = await widget.client.putIconModel(model);
      if (mounted) {
        setState(() {
          _models = m;
          _message = 'Saved. New icons use ${m.model ?? 'the default'}.';
        });
      }
    } on Object catch (e) {
      if (mounted) setState(() => _message = iconErrorWords(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_missing) return const SizedBox.shrink();
    final theme = Theme.of(context);
    final m = _models;
    final ids = m?.models.map((x) => x.id).toList() ?? const <String>[];
    return Padding(
      key: const Key('image-model'),
      padding: const EdgeInsets.only(top: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            Text('Image model', style: theme.textTheme.titleSmall),
            const SizedBox(width: 4),
            const HelpTip(HelpTopic.imageModel, dense: true),
          ]),
          Text('Draws the icon of every phone app.', style: theme.textTheme.bodySmall),
          const SizedBox(height: 4),
          if (m == null && _message == null)
            const LinearProgressIndicator()
          else if (m != null && m.fromEnv)
            Text('${m.model} (set by .env, FACTORY_IMAGE_MODEL)', key: const Key('image-model-env'))
          else if (m != null && ids.isEmpty)
            Text(m.line ?? noModelsWords, key: const Key('image-model-none'))
          else if (m != null)
            DropdownButton<String>(
              key: const Key('image-model-choice'),
              value: ids.contains(m.model) ? m.model : null,
              isExpanded: true,
              onChanged: _busy
                  ? null
                  : (v) {
                      if (v != null && v != m.model) _save(v == m.defaultModel ? '' : v);
                    },
              items: [
                for (final x in m.models)
                  DropdownMenuItem(
                    value: x.id,
                    child: Text(imageModelLabel(x, defaultModel: m.defaultModel),
                        overflow: TextOverflow.ellipsis),
                  ),
              ],
            ),
          if (_message != null) Text(_message!, key: const Key('image-model-message')),
        ],
      ),
    );
  }
}
