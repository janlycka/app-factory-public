// M58 A1 (docs/milestones/M58.criteria.md, Jan: "windows like approve the spec and approve
// the result should also receive a glass left pane"): an approval page as one window, as Runs
// and an opened run show it (GlassWindow): the glass pane on the left holds what is decided
// there (the decision buttons, the choices, the warnings, Back), the white sheet on the right
// holds the document. The window's top is at the title bar's bottom; the side and bottom
// margins stay.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'apps_screen.dart' show paneWidthFor;
import 'document_page.dart';
import 'glass.dart';
import 'ribbon.dart' show PageName;

/// One column of the document in the sheet: its key, its content, the widest it gets.
typedef SheetColumn = ({Key? key, List<Widget> children, double maxWidth});

class ApprovalWindow extends StatelessWidget {
  const ApprovalWindow({
    super.key,
    required this.pane,
    required this.columns,
    required this.title,
    this.crumb,
    this.singleKey,
    this.scrollTogether = true,
    this.paneKey = defaultPaneKey,
    this.sheetKey = defaultSheetKey,
  });

  /// What sits on the glass, top to bottom, under the header.
  final List<Widget> pane;

  /// The header at the glass's top left, as an opened run's (M48 V2): the back arrow on a
  /// pushed page, then "[crumb] > [title]" as the ribbon's [PageName]. The screen's
  /// [FactoryScaffold] then draws no header (`ownHeader`).
  final String title;
  final String? crumb;

  /// The document's columns in the sheet, left to right; side by side when each gets at
  /// least [DocumentStyle.minSheet], else one under the other: in one sheet keyed
  /// [singleKey] when given, else each keeping its key.
  final List<SheetColumn> columns;
  final Key? singleKey;

  /// Side by side, whether the columns scroll as one (the spec's two columns) or each on
  /// its own (the result's screenshot stays in view while the document scrolls, M25 R1).
  final bool scrollTogether;
  final Key paneKey;
  final Key sheetKey;

  static const defaultPaneKey = Key('approval-pane');
  static const defaultSheetKey = Key('approval-sheet');

  /// The glass pane's inset.
  static const double panePadding = 24;

  @override
  Widget build(BuildContext context) {
    // As Runs' window (M48 W2): the side and bottom margins of a page's sheet.
    const margin = PageSheet.margin;
    return Padding(
      padding: const EdgeInsets.fromLTRB(margin, 0, margin, margin),
      child: LayoutBuilder(
        builder: (context, box) => GlassWindow(
          paneWidth: paneWidthFor(box.maxWidth),
          paneKey: paneKey,
          sheetKey: sheetKey,
          pane: Material(
            type: MaterialType.transparency,
            // One body size on the glass too (M22 D1), in the glass's light text.
            child: Builder(
              builder: (context) => DefaultTextStyle.merge(
                style: DocumentStyle.of(context).body,
                child: SingleChildScrollView(
                  key: const Key('approval-pane-scroll'),
                  primary: false,
                  padding: const EdgeInsets.fromLTRB(12, 12, panePadding, panePadding),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      _header(context),
                      Padding(
                        padding: const EdgeInsets.only(left: panePadding - 12),
                        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: pane),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          sheet: _Sheet(columns: columns, singleKey: singleKey, scrollTogether: scrollTogether),
        ),
      ),
    );
  }
}

extension on ApprovalWindow {
  Widget _header(BuildContext context) {
    final pushed = ModalRoute.of(context)?.impliesAppBarDismissal ?? false;
    return Column(
      key: const Key('approval-header'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        ConstrainedBox(
          // The page's header, as [FactoryScaffold] draws it on other pages.
          key: const Key('page-header'),
          constraints: const BoxConstraints(minHeight: 56),
          child: Row(
            children: [
              if (pushed) ...[
                const BackButton(key: Key('ribbon-back')),
                const SizedBox(width: 4),
                Container(width: 1, height: 40, color: GlassColors.edge),
                const SizedBox(width: 12),
              ] else
                const SizedBox(width: ApprovalWindow.panePadding - 12),
              // M29: "App > Approve the …" as the ribbon drew it; the app's name gives way first.
              Expanded(
                child: PageName(
                  crumb: crumb,
                  title: title,
                  titleKey: const Key('ribbon-title'),
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
            ],
          ),
        ),
        const Divider(height: 24, thickness: 1, color: GlassColors.edge),
      ],
    );
  }
}

class _Sheet extends StatelessWidget {
  const _Sheet({required this.columns, required this.singleKey, required this.scrollTogether});

  final bool scrollTogether;

  final List<SheetColumn> columns;
  final Key? singleKey;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, box) {
        final width = box.maxWidth;
        final inner = DocumentStyle.sheetPadding(width);
        final shown = [
          for (final c in columns)
            if (c.children.isNotEmpty) c,
        ];
        const gap = DocumentStyle.gap;
        final sideBySide =
            shown.length > 1 && width - 2 * inner >= shown.length * DocumentStyle.minSheet + (shown.length - 1) * gap;
        final Widget content;
        if (sideBySide) {
          // Each column as wide as its share, at most its own widest; the first takes the rest.
          final room = width - 2 * inner - (shown.length - 1) * gap;
          final rest = shown.skip(1).fold<double>(0, (s, c) => s + math.min(c.maxWidth, room / shown.length));
          double widthOf(int i, SheetColumn c) =>
              i == 0 ? math.min(c.maxWidth, room - rest) : math.min(c.maxWidth, room / shown.length);
          if (!scrollTogether) {
            return Padding(
              padding: EdgeInsets.symmetric(horizontal: inner),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final (i, c) in shown.indexed) ...[
                    if (i > 0) const SizedBox(width: gap),
                    SizedBox(
                      width: widthOf(i, c),
                      child: SingleChildScrollView(
                        primary: false,
                        padding: EdgeInsets.symmetric(vertical: inner),
                        child: DocumentSheet(key: c.key, onGlass: true, padding: 0, children: c.children),
                      ),
                    ),
                  ],
                ],
              ),
            );
          }
          content = Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final (i, c) in shown.indexed) ...[
                if (i > 0) const SizedBox(width: gap),
                SizedBox(
                  width: widthOf(i, c),
                  child: DocumentSheet(key: c.key, onGlass: true, padding: 0, children: c.children),
                ),
              ],
            ],
          );
        } else {
          // One under the other: one sheet keyed [singleKey]; without one, each column
          // keeps its own key, a gap between them.
          final single = singleKey;
          content = Align(
            alignment: Alignment.topLeft,
            child: SizedBox(
              width: math.min(DocumentStyle.textSheet, width - 2 * inner),
              child: single != null
                  ? DocumentSheet(
                      key: single,
                      onGlass: true,
                      padding: 0,
                      children: [
                        for (final (i, c) in shown.indexed) ...[
                          if (i > 0) const SizedBox(height: DocumentStyle.section),
                          ...c.children,
                        ],
                      ],
                    )
                  : Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        for (final (i, c) in shown.indexed) ...[
                          if (i > 0) const SizedBox(height: DocumentStyle.section),
                          DocumentSheet(key: c.key, onGlass: true, padding: 0, children: c.children),
                        ],
                      ],
                    ),
            ),
          );
        }
        return SingleChildScrollView(
          key: const Key('approval-sheet-scroll'),
          primary: false,
          padding: EdgeInsets.all(inner),
          child: content,
        );
      },
    );
  }
}

/// A heading on the glass pane: a small capital line, as the panes' sections.
class PaneHeading extends StatelessWidget {
  const PaneHeading(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: Text(
      text,
      style: Theme.of(context).textTheme.titleMedium?.copyWith(color: GlassColors.text, fontWeight: FontWeight.w600),
    ),
  );
}
