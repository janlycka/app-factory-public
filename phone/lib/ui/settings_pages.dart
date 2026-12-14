// M50 S2: each part of Settings on its own page, in the kit's look: navy,
// a top bar, and a white card holding the fields as pearl rows.
import 'package:material_ui/material_ui.dart';

import '../settings/first_start_screen.dart';
import '../settings/settings.dart';
import '../speech/speech_setup.dart';
import 'kit.dart';

/// The light theme for what sits on a white card: the app's theme is dark
/// navy, so fields and list tiles on white need dark text.
final ThemeData whiteCardTheme = ThemeData(
  colorScheme: ColorScheme.fromSeed(
    seedColor: navy,
    brightness: Brightness.light,
    surface: Colors.white,
  ),
);

/// [child] with the light theme and dark text, for a white card.
Widget onWhite(Widget child) => Theme(
  data: whiteCardTheme,
  child: DefaultTextStyle.merge(
    style: const TextStyle(color: OnWhite.ink),
    child: child,
  ),
);

/// The category titles, on screen: the rows, the pages and the crumbs.
abstract final class SettingsTitles {
  static const repository = 'Ideas repository';
  static const ai = 'AI';
  static const voice = 'Voice';
}

class RepositorySettingsPage extends StatelessWidget {
  const RepositorySettingsPage({super.key, required this.settings, this.tools});

  final SettingsController settings;
  final SetupTools? tools;

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: SettingsTitles.repository,
    children: [
      RepoField(settings: settings),
      TokenField(settings: settings, tools: tools),
    ],
  );
}

class AiSettingsPage extends StatelessWidget {
  const AiSettingsPage({super.key, required this.settings, this.tools});

  final SettingsController settings;
  final SetupTools? tools;

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: SettingsTitles.ai,
    children: [ModelFields(settings: settings, tools: tools)],
  );
}

/// The Voice page (the class keeps its old name; on screen it is "Voice").
class DictationSettingsPage extends StatelessWidget {
  const DictationSettingsPage({super.key, required this.settings, this.speech});

  final SettingsController settings;
  final SpeechSetup? speech;

  static const languageKey = LanguageField.fieldKey;

  @override
  Widget build(BuildContext context) => _SettingsPage(
    title: SettingsTitles.voice,
    children: [
      LanguageField(settings: settings),
      if (speech case final speech?) SpeechModelRow(speech),
    ],
  );
}

/// What the mic listens for; saved as soon as it is chosen.
class LanguageField extends StatefulWidget {
  const LanguageField({super.key, required this.settings});

  final SettingsController settings;

  static const fieldKey = Key('settings-language');

  @override
  State<LanguageField> createState() => _LanguageFieldState();
}

class _LanguageFieldState extends State<LanguageField> {
  String? _saved;

  Future<void> _language(String? language) async {
    if (language == null) return;
    await widget.settings.update(
      widget.settings.value.copyWith(dictationLanguage: language),
    );
    if (mounted) setState(() => _saved = 'Saved.');
  }

  @override
  Widget build(BuildContext context) => DropdownButtonFormField<String>(
    key: LanguageField.fieldKey,
    initialValue: widget.settings.value.dictationLanguage,
    decoration: InputDecoration(labelText: 'Language', helperText: _saved),
    items: [
      for (final e in AppSettings.dictationLanguages.entries)
        DropdownMenuItem(value: e.key, child: Text(e.value)),
    ],
    onChanged: _language,
  );
}

class _SettingsPage extends StatelessWidget {
  const _SettingsPage({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => NavyPage(
    appBar: AppBar(
      title: Text(title),
      backgroundColor: navy,
      foregroundColor: OnNavy.text,
      surfaceTintColor: Colors.transparent,
    ),
    child: ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
      children: [
        WhiteCard(
          padding: const EdgeInsets.all(12),
          child: onWhite(
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final (i, field) in children.indexed) ...[
                  if (i > 0) const SizedBox(height: 10),
                  PearlRow(child: field),
                ],
              ],
            ),
          ),
        ),
      ],
    ),
  );
}

// Source: Idea to Repo, lib/ui/settings_screen.dart (commit f6dc56b). Changed for App Factory.
/// The speech model: whether it is on the phone, and a menu to download
/// it, save it to a file (to install on another phone without downloading
/// again) or open it from one.
class SpeechModelRow extends StatelessWidget {
  const SpeechModelRow(this._setup, {super.key});

  static const menuKey = Key('speech-model-menu');
  final SpeechSetup _setup;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: _setup,
    builder: (context, _) {
      final ready = _setup.ready ?? false;
      final mb = (_setup.speech.modelBytes / 1e6).round();
      final n = ((_setup.progress ?? 0) * 100).floor();
      final files = _setup.speech.canMoveModel;
      final status = switch (_setup.task) {
        ModelTask.downloading => 'Downloading… $n %',
        ModelTask.opening when n < 100 => 'Opening… $n %',
        ModelTask.opening => 'Checking…',
        ModelTask.saving => 'Saving… $n %',
        null when ready => 'On the phone ($mb MB)',
        null => 'Not downloaded yet ($mb MB)',
      };
      return ListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('Speech model'),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(status),
            if (_setup.message case final message?)
              Semantics(liveRegion: true, child: Text(message)),
          ],
        ),
        trailing: _setup.busy || (ready && !files)
            ? null
            : PopupMenuButton<void Function()>(
                key: menuKey,
                tooltip: 'Speech model',
                onSelected: (action) => action(),
                itemBuilder: (context) => [
                  if (!ready) ...[
                    PopupMenuItem(
                      value: _setup.download,
                      child: const ListTile(
                        leading: Icon(Icons.download),
                        title: Text('Download'),
                      ),
                    ),
                    if (files)
                      PopupMenuItem(
                        value: () => _setup.download(thenSave: true),
                        child: const ListTile(
                          leading: Icon(Icons.save_alt),
                          title: Text('Download and save to a file…'),
                        ),
                      ),
                  ] else if (files)
                    PopupMenuItem(
                      value: _setup.save,
                      child: const ListTile(
                        leading: Icon(Icons.save_alt),
                        title: Text('Save to a file…'),
                      ),
                    ),
                  if (files)
                    PopupMenuItem(
                      value: _setup.open,
                      child: const ListTile(
                        leading: Icon(Icons.folder_open),
                        title: Text('Open from a file…'),
                      ),
                    ),
                ],
              ),
      );
    },
  );
}
