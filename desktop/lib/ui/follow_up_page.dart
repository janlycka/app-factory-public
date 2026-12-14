// M23 A2 (docs/milestones/M23.criteria.md): "Add a feature" and "Report a bug" each open
// this page: a large field, Send and Cancel. Send starts a follow-up of kind `feature` or
// `fix` (ADR-013) and replaces this page with the new run; a refusal shows the engine's
// fixed reason in place and keeps the text (house style: no SnackBar).
// M57 P4: "Make an icon" on an app's page opens it with the request already written.
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import 'app_icon.dart' show iconErrorWords, noModelsWords;
import 'document_page.dart';
import 'help.dart';
import 'ribbon.dart';
import 'routes.dart';
import 'run_view.dart';

class FollowUpPage extends StatefulWidget {
  const FollowUpPage({
    super.key,
    required this.client,
    required this.appId,
    required this.appTitle,
    required this.kind,
    this.initialText = '',
    this.requiresImageModel = false,
  });

  /// M57 P4: the request already written (Make an icon), for Jan to read, change and send.
  final String initialText;
  final bool requiresImageModel;

  final EngineClient client;
  final String appId;
  final String appTitle;

  /// feature | fix
  final String kind;

  bool get isFix => kind == 'fix';

  String get title => isFix ? 'Report a bug in $appTitle' : 'Add a feature to $appTitle';

  @override
  State<FollowUpPage> createState() => _FollowUpPageState();
}

class _FollowUpPageState extends State<FollowUpPage> {
  late final _text = TextEditingController(text: widget.initialText);
  bool _sending = false;
  String? _message;
  bool _checkingImageModel = false;
  bool _hasImageModel = false;
  String? _imageModelIssue;

  bool get _canSend => !_sending && _text.text.trim().isNotEmpty &&
      (!widget.requiresImageModel || _hasImageModel);

  @override
  void initState() {
    super.initState();
    if (widget.requiresImageModel) _checkImageModel();
  }

  Future<void> _checkImageModel() async {
    if (_checkingImageModel || _sending) return;
    setState(() {
      _checkingImageModel = true;
      _hasImageModel = false;
      _imageModelIssue = null;
    });
    try {
      final models = await widget.client.iconModels();
      if (!mounted) return;
      setState(() {
        // An explicit model can be used even when the server does not list its models.
        _hasImageModel = models?.model?.trim().isNotEmpty ?? false;
        if (!_hasImageModel) {
          _imageModelIssue = models == null ? 'This engine cannot draw icons.' : models.line ?? noModelsWords;
        }
      });
    } on Object catch (e) {
      if (mounted) setState(() => _imageModelIssue = iconErrorWords(e));
    } finally {
      if (mounted) setState(() => _checkingImageModel = false);
    }
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (!_canSend) return;
    final text = _text.text.trim();
    setState(() {
      _sending = true;
      _message = null;
    });
    try {
      final runId = await widget.client.startFollowUp(widget.appId, text, widget.kind);
      if (!mounted) return;
      await Navigator.of(context).pushReplacement(
        instantRoute<void>((_) => RunViewScreen(client: widget.client, runId: runId)),
      );
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _message = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _message = '$e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return FactoryScaffold(
      title: widget.isFix ? 'Report a bug' : 'Add a feature',
      crumb: widget.appTitle,
      onRefresh: widget.requiresImageModel ? _checkImageModel : null,
      body: DocumentPage(
        singleKey: const Key('follow-up-sheet'),
        left: [
          Row(
            children: [
              Flexible(child: DocumentTitle(widget.title)),
              const SizedBox(width: 4),
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: HelpTip(widget.isFix ? HelpTopic.reportBug : HelpTopic.addFeature),
              ),
            ],
          ),
          Text(widget.isFix
              ? 'Say what goes wrong and when. App Factory writes a spec for the fix; nothing '
                  'is built until you approve it.'
              : 'Say what the app should also do. App Factory writes a spec for the change; '
                  'nothing is built until you approve it.'),
          const SizedBox(height: 16),
          TextField(
            key: const Key('follow-up-text'),
            controller: _text,
            autofocus: true,
            minLines: 8,
            maxLines: 16,
            maxLength: 4000,
            decoration: const InputDecoration(border: OutlineInputBorder()),
            onChanged: (_) => setState(() => _message = null),
          ),
          if (_message != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(_message!, key: const Key('app-message'), style: TextStyle(color: colors.error)),
            ),
          if (_checkingImageModel || _imageModelIssue != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                _checkingImageModel ? 'Checking for an image model…' : _imageModelIssue!,
                style: TextStyle(color: _checkingImageModel ? colors.onSurfaceVariant : colors.error),
              ),
            ),
          const SizedBox(height: 16),
          Row(
            children: [
              FilledButton(
                key: const Key('send'),
                onPressed: _canSend ? _send : null,
                child: Text(_sending ? 'Sending…' : 'Send'),
              ),
              const SizedBox(width: 12),
              TextButton(
                key: const Key('cancel'),
                onPressed: _sending ? null : () => Navigator.of(context).pop(),
                child: const Text('Cancel'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
