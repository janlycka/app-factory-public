// M27 S3 (docs/milestones/M27.criteria.md, ADR-028 section 1): every dialog reads like a
// document. A sheet in the document look with its margins, a title in the document title's
// style, sections under [DocumentHeading]s, body text at the body size and the actions at
// the bottom right. It is as tall as its content and scrolls only when that is taller than
// the window.
//
//     showDialog(context: context, builder: (_) => DocumentDialog(
//       title: 'Retire this rule',
//       children: [Text('...'), const DocumentHeading('Why'), field],
//       actions: [cancel, confirm],
//     ));
import 'package:material_ui/material_ui.dart';

import 'document_page.dart';
import 'help.dart';

class DocumentDialog extends StatelessWidget {
  const DocumentDialog({
    super.key,
    required this.title,
    this.help,
    this.children = const [],
    this.actions = const [],
    this.width = DocumentStyle.dialogWidth,
    this.closeKey,
  });

  final String title;

  /// An (i) right of the title with this topic's help.
  final HelpTopic? help;

  /// The dialog's text: paragraphs, fields and [DocumentHeading] sections.
  final List<Widget> children;

  /// The buttons, at the bottom right (the confirming one last).
  final List<Widget> actions;

  /// The widest the sheet gets; a narrower window makes it narrower.
  final double width;

  /// Shows a close button (an X) right of the title, with this key.
  final Key? closeKey;

  /// The key of the scroll view around [children].
  static const scrollKey = Key('document-dialog-scroll');

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    const pad = DocumentStyle.dialogPadding;
    final heading = Text(title, key: const Key('document-dialog-title'), style: style.dialogTitle);
    return Dialog(
      backgroundColor: style.sheet,
      surfaceTintColor: Colors.transparent,
      shadowColor: style.shadow,
      insetPadding: EdgeInsets.all(DocumentStyle.pageMargin(MediaQuery.sizeOf(context).width)),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(DocumentStyle.radius),
        side: BorderSide(color: style.edge),
      ),
      child: SizedBox(
        width: width,
        child: DefaultTextStyle.merge(
          style: style.body,
          child: ListTileTheme.merge(
            contentPadding: EdgeInsets.zero,
            horizontalTitleGap: 8,
            titleTextStyle: style.body,
            subtitleTextStyle: style.note,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: EdgeInsets.fromLTRB(pad, closeKey == null ? pad : pad - 8, closeKey == null ? pad : 8, 0),
                  child: Row(
                    children: [
                      Expanded(
                        child: help == null
                            ? heading
                            : Row(children: [Flexible(child: heading), const SizedBox(width: 4), HelpTip(help!)]),
                      ),
                      if (closeKey case final key?)
                        IconButton(
                          key: key,
                          tooltip: 'Close',
                          onPressed: () => Navigator.of(context).pop(),
                          icon: const Icon(Icons.close),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: DocumentStyle.titleBelow),
                Flexible(
                  child: SingleChildScrollView(
                    key: scrollKey,
                    primary: false,
                    padding: EdgeInsets.fromLTRB(pad, 0, pad, actions.isEmpty ? pad : 0),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: children,
                    ),
                  ),
                ),
                if (actions.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(pad, DocumentStyle.section, pad, pad),
                    child: Wrap(
                      key: const Key('document-dialog-actions'),
                      alignment: WrapAlignment.end,
                      spacing: 8,
                      runSpacing: 8,
                      children: actions,
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
