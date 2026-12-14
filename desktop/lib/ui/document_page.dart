// M22 (docs/milestones/M22.criteria.md): a page that reads like a document. Paper sheets
// on a darker page, centred with margins; two columns when the window holds two sheets of
// at least [DocumentPage.minSheet] px and there is a second column, else one. One scroll
// view around everything, so the two columns scroll together. One body style
// ([DocumentPage.bodyStyle]), one heading style ([DocumentHeading]) and one bigger title
// ([DocumentTitle]).
// M25 R4: every size, space, colour and width of the document look is defined once, in
// [DocumentStyle]; the dashboard, both spec pages, the result approval, the app page, the
// pitch viewer's chrome and the run view take theirs from it.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'app_theme.dart';
import 'glass.dart';
import 'help.dart';

/// M25 R4: the document look, defined once. Type sizes come from the theme (the body is its
/// bodyLarge); the title and headings are the body's font made bigger and bold.
class DocumentStyle {
  DocumentStyle(this.theme);

  factory DocumentStyle.of(BuildContext context) => DocumentStyle(Theme.of(context));

  final ThemeData theme;

  ColorScheme get colors => theme.colorScheme;

  // Type scale.
  static const double titleSize = 28;
  static const double headingSize = 18;
  static const double subheadingSize = 17;
  static const double minorHeadingSize = 16.5;

  /// M27 S3: a dialog's title, between a section heading and a page title.
  static const double dialogTitleSize = 22;

  /// The one body style: the theme's bodyLarge with an even line height.
  TextStyle get body => theme.textTheme.bodyLarge!.copyWith(
    height: 1.5,
    letterSpacing: 0.1,
    color: colors.onSurface,
  );

  /// The page's one title, at the top of the first sheet.
  TextStyle get title => body.copyWith(fontSize: titleSize, fontWeight: FontWeight.w700, height: 1.25);

  /// A dialog's title (M27 S3): the page title's look, a size smaller.
  TextStyle get dialogTitle => title.copyWith(fontSize: dialogTitleSize);

  /// A section heading: the body size plus a little, bold.
  TextStyle get heading => body.copyWith(fontSize: headingSize, fontWeight: FontWeight.w700, height: 1.3);

  /// A heading inside a section (a report's `##`, a group of findings): a size between
  /// the body and a section heading, bold.
  TextStyle get subheading => body.copyWith(fontSize: subheadingSize, fontWeight: FontWeight.w700);

  /// A report's `###`: a shade over the body, bold, so a report's three heading levels
  /// stay three sizes (M18 R3) and none is bigger than a section heading (M25 R3).
  TextStyle get minorHeading => body.copyWith(fontSize: minorHeadingSize, fontWeight: FontWeight.w700);

  /// A quieter line (a hint, a caption): body size, a softer colour.
  TextStyle get note => body.copyWith(color: colors.onSurfaceVariant);

  /// Code: a mono font at the body size.
  TextStyle get code => body.copyWith(fontFamily: 'monospace', letterSpacing: 0);

  // Spacing. More space above a heading than below it, so it belongs to what follows.
  static const double headingAbove = 28;
  static const double headingBelow = 6;
  static const double subheadingAbove = 16;
  static const double titleBelow = 8;
  static const double paragraph = 8;
  static const double listItem = 4;
  static const double listIndent = 24;
  static const double section = 24;

  /// Space around the sheets (the page margin) and inside them; smaller on a narrow window.
  static double pageMargin(double width) => width < 800 ? 24 : 32;
  static double sheetPadding(double width) => width < 800 ? 24 : 48;

  /// Padding inside a side sheet (the result's screenshot and actions): narrower than the
  /// text sheet's, so the frame and the buttons keep their room.
  static const double sidePadding = 24;

  // Widths.
  static const double textSheet = 760;
  static const double minSheet = 560;
  static const double gap = 32;
  static const double shotSheet = 360;
  static const double actionSheet = 320;

  /// M27 S3: a dialog's widest width and the margin inside it.
  static const double dialogWidth = 640;
  static const double dialogPadding = 32;

  // Sheets. M34 T1: white sheets with radius 12 on a navy page, a light bevel (a lighter
  // top-left edge, a darker bottom-right one) and a light shadow.
  static const double radius = 12;
  static const double sheetElevation = 2;
  static Color pageColor(ColorScheme colors) => AppTheme.navy;

  /// A shade off pure white, so the bevel's white top-left edge shows.
  static Color sheetColor(ColorScheme colors) => const Color(0xFFFAFBFD);

  /// M34 T3: the frame around the main view, the ribbon and the side rail alike.
  static Color frameColor(ColorScheme colors) => colors.surfaceContainer;
  Color get page => pageColor(colors);
  /// M64: dark mode's ink, from the sheets' palette.
  Color get sheet => SheetPalette.of(theme).ink ? SheetPalette.of(theme).sheet : sheetColor(colors);
  Color get frame => frameColor(colors);
  Color get edge => colors.outlineVariant;
  Color get shadow => colors.shadow.withValues(alpha: 0.5);

  /// The bevel's top-left edge: lighter than the sheet.
  Color get bevelLight => SheetPalette.of(theme).bevelLight;

  /// The bevel's bottom-right edge: a little darker than the sheet, towards the navy.
  Color get bevelDark => Color.lerp(sheet, page, 0.22)!;

  /// A sheet's shape: radius 12 with the bevel.
  BevelBorder get sheetShape => BevelBorder(
    borderRadius: const BorderRadius.all(Radius.circular(radius)),
    light: bevelLight,
    dark: bevelDark,
  );
}

/// M34 T1: a rounded rectangle whose 1 px edge is [light] on the top and left and [dark] on
/// the bottom and right, split along the diagonal from the bottom-left to the top-right
/// corner: light catching a sheet lying on the page.
class BevelBorder extends RoundedRectangleBorder {
  const BevelBorder({super.borderRadius, required this.light, required this.dark, this.width = 1});

  final Color light;
  final Color dark;
  final double width;

  @override
  EdgeInsetsGeometry get dimensions => EdgeInsets.all(width);

  @override
  void paint(Canvas canvas, Rect rect, {TextDirection? textDirection}) {
    final outline = borderRadius.resolve(textDirection).toRRect(rect).deflate(width / 2);
    final stroke = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = width;
    final upperLeft = Path()
      ..moveTo(rect.left, rect.top)
      ..lineTo(rect.right, rect.top)
      ..lineTo(rect.left, rect.bottom)
      ..close();
    final lowerRight = Path()
      ..moveTo(rect.right, rect.top)
      ..lineTo(rect.right, rect.bottom)
      ..lineTo(rect.left, rect.bottom)
      ..close();
    for (final (part, colour) in [(upperLeft, light), (lowerRight, dark)]) {
      canvas
        ..save()
        ..clipPath(part)
        ..drawRRect(outline, stroke..color = colour)
        ..restore();
    }
  }

  @override
  BevelBorder copyWith({BorderSide? side, BorderRadiusGeometry? borderRadius}) =>
      BevelBorder(borderRadius: borderRadius ?? this.borderRadius, light: light, dark: dark, width: width);

  @override
  BevelBorder scale(double t) =>
      BevelBorder(borderRadius: borderRadius * t, light: light, dark: dark, width: width * t);

  @override
  bool operator ==(Object other) =>
      other is BevelBorder &&
      other.borderRadius == borderRadius &&
      other.light == light &&
      other.dark == dark &&
      other.width == width;

  @override
  int get hashCode => Object.hash(borderRadius, light, dark, width);
}

/// M34 T1: what sits straight on the navy page, outside every sheet (a title, a progress
/// bar, an empty page's words, buttons): the page's colour behind it and the page's theme
/// ([AppTheme.onNavy]: light text, lighter accents), so it reads on the navy. A
/// [DocumentSheet] below takes the app's own theme back; dialogs open in their own route and
/// stay light.
class OnPage extends StatelessWidget {
  const OnPage({super.key, required this.child});

  final Widget child;

  /// The theme around the page (the one sheets use), wherever below an [OnPage].
  static ThemeData sheetTheme(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<_SheetTheme>()?.theme ?? Theme.of(context);

  @override
  Widget build(BuildContext context) {
    final light = sheetTheme(context);
    final page = AppTheme.onNavy(light);
    return _SheetTheme(
      theme: light,
      child: ColoredBox(
        color: DocumentStyle(light).page,
        child: Theme(
          data: page,
          child: DefaultTextStyle.merge(
            style: TextStyle(color: page.colorScheme.onSurface),
            child: IconTheme.merge(data: IconThemeData(color: page.colorScheme.onSurface), child: child),
          ),
        ),
      ),
    );
  }
}

/// M34 T1: a screen that draws straight on the page (Inbox, the setup checklist) has its
/// body in one light sheet with [margin] of navy around it. [FactoryScaffold.onSheet] puts
/// it there. M44 W1: the sheet is the Dashboard's milky glass ([MilkyPanel]).
class PageSheet extends StatelessWidget {
  const PageSheet({super.key, required this.child});

  final Widget child;

  static const double margin = 24;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.all(margin),
    child: MilkyPanel(key: const Key('page-sheet'), child: child),
  );
}

class _SheetTheme extends InheritedWidget {
  const _SheetTheme({required this.theme, required super.child});

  final ThemeData theme;

  @override
  bool updateShouldNotify(_SheetTheme old) => theme != old.theme;
}

class DocumentPage extends StatelessWidget {
  const DocumentPage({
    super.key,
    required this.left,
    this.right = const [],
    this.leftEnd = const [],
    this.rightMaxWidth = maxSheet,
    this.leftKey,
    this.rightKey,
    this.singleKey,
    this.flushTop = false,
  });

  /// M52 U1 (Jan): the sheets start right under the title bar (0 px), as Runs' window; the
  /// side and bottom margins stay.
  final bool flushTop;

  /// The first column's content; in one column it comes first.
  final List<Widget> left;

  /// The second column's content; in one column it follows [left]. Empty: one sheet only,
  /// whatever the window's width.
  final List<Widget> right;

  /// The end of the first column (its buttons); in one column it comes after [right].
  final List<Widget> leftEnd;

  /// The second sheet may be wider than [maxSheet] (a chart needs room); never narrower.
  final double rightMaxWidth;
  final Key? leftKey;
  final Key? rightKey;
  final Key? singleKey;

  static const double maxSheet = DocumentStyle.textSheet;
  static const double minSheet = DocumentStyle.minSheet;
  static const double gap = DocumentStyle.gap;

  /// The page around the sheets: a shade darker than the paper.
  static Color background(ColorScheme colors) => DocumentStyle.pageColor(colors);

  /// The one body style on a document page ([DocumentStyle.body]).
  static TextStyle bodyStyle(ThemeData theme) => DocumentStyle(theme).body;

  /// Space around the sheets and inside them; smaller on a narrow window.
  static double outerMargin(double width) => DocumentStyle.pageMargin(width);
  static double innerMargin(double width) => DocumentStyle.sheetPadding(width);

  /// Two columns when two sheets of [minSheet] and the gap fit inside the outer margins.
  static bool twoColumns(double width) => width >= 2 * minSheet + gap + 2 * outerMargin(width);

  @override
  Widget build(BuildContext context) {
    return OnPage(
      child: LayoutBuilder(
        builder: (context, constraints) {
          final width = constraints.maxWidth;
          final outer = outerMargin(width);
          final inner = innerMargin(width);
          final Widget sheets;
          if (right.isNotEmpty && twoColumns(width)) {
            final room = width - 2 * outer - gap;
            final leftWidth = math.min(maxSheet, room / 2);
            final rightWidth = math.min(rightMaxWidth, room - leftWidth);
            sheets = Row(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: leftWidth,
                  child: DocumentSheet(key: leftKey, padding: inner, children: [...left, ...leftEnd]),
                ),
                const SizedBox(width: gap),
                SizedBox(
                  width: rightWidth,
                  child: DocumentSheet(key: rightKey, padding: inner, children: right),
                ),
              ],
            );
          } else {
            sheets = SizedBox(
              width: math.min(maxSheet, width - 2 * outer),
              child: DocumentSheet(
                key: singleKey,
                padding: inner,
                children: [...left, ...right, ...leftEnd],
              ),
            );
          }
          // Not the primary scroll view: each page starts at its top (M22 D9). A scroll view
          // shrinks to its content under a Scaffold body's loose height; the page fills the
          // height, so a short page has no band of another colour below it (M23).
          return ConstrainedBox(
            constraints: BoxConstraints(
              minHeight: constraints.maxHeight.isFinite ? constraints.maxHeight : 0,
            ),
            child: SingleChildScrollView(
              primary: false,
              padding: EdgeInsets.fromLTRB(outer, flushTop ? 0 : outer, outer, outer),
              child: Center(child: sheets),
            ),
          );
        },
      ),
    );
  }
}

/// One sheet of paper: lighter than the page, a thin edge and a soft shadow, inner margins.
class DocumentSheet extends StatelessWidget {
  const DocumentSheet({super.key, required this.padding, required this.children, this.onGlass = false});

  final double padding;
  final List<Widget> children;

  /// M38 M1: the sheet lies on glass (MilkyGlass) that draws its paper, edge and shadow;
  /// the sheet itself is then see-through and keeps only its theme and margins.
  /// M44 W1: without it the sheet draws its own milky glass ([MilkyPanel]).
  final bool onGlass;

  @override
  Widget build(BuildContext context) {
    // M34 T1: a sheet on the navy page takes the app's own (light) theme back.
    final theme = OnPage.sheetTheme(context);
    final style = DocumentStyle(theme);
    final body = style.body;
    final content = Padding(
      // A sheet that opens with a heading drops the heading's space above, so its first
      // line starts at the margin, level with the other sheet's title.
      padding: EdgeInsets.all(
        padding,
      ).copyWith(
        top: children.firstOrNull is DocumentHeading || children.firstOrNull is OpensWithHeading
            ? math.max(0.0, padding - DocumentHeading.above)
            : padding,
      ),
      child: DefaultTextStyle.merge(
        style: body,
        child: ListTileTheme.merge(
          contentPadding: EdgeInsets.zero,
          horizontalTitleGap: 8,
          titleTextStyle: body,
          subtitleTextStyle: style.note,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
        ),
      ),
    );
    // A Material, not a DecoratedBox: the checkbox rows draw their ink on it.
    return Theme(
      data: theme,
      child: onGlass
          ? Material(type: MaterialType.transparency, child: content)
          : MilkyPanel(child: content),
    );
  }
}

/// M43 F4 (docs/milestones/M43.criteria.md): [child] begins with a [DocumentHeading] (with
/// its space above): first on a sheet, it drops that space as a bare heading does, so its
/// heading is level with the other sheet's.
class OpensWithHeading extends StatelessWidget {
  const OpensWithHeading({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) => child;
}

/// A section heading: the body size plus a little, bold; more space above than below.
class DocumentHeading extends StatelessWidget {
  const DocumentHeading(this.text, {super.key, this.help});

  final String text;

  /// M23 H3: an (i) after the heading with this topic's help.
  final HelpTopic? help;

  /// Space above a heading; more than [below], so a heading belongs to what follows.
  static const double above = DocumentStyle.headingAbove;
  static const double below = DocumentStyle.headingBelow;

  static TextStyle style(ThemeData theme) => DocumentStyle(theme).heading;

  @override
  Widget build(BuildContext context) {
    final title = Text(text, style: style(Theme.of(context)));
    return Padding(
      padding: const EdgeInsets.only(top: above, bottom: below),
      child: switch (help) {
        null => title,
        final topic => Row(
          children: [Flexible(child: title), const SizedBox(width: 4), HelpTip(topic)],
        ),
      },
    );
  }
}

/// A [DocumentHeading] with its (i) beside it, outside the heading itself: the heading
/// keeps one text and its own spacing, and the (i) does not make the line taller (M23 H3).
class DocumentHeadingWithHelp extends StatelessWidget {
  const DocumentHeadingWithHelp(this.text, this.topic, {super.key});

  final String text;
  final HelpTopic topic;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.end,
    children: [
      Flexible(child: DocumentHeading(text)),
      const SizedBox(width: 4),
      Padding(
        padding: const EdgeInsets.only(bottom: DocumentHeading.below),
        child: HelpTip(topic),
      ),
    ],
  );
}

/// The page's one title, at the top of the first sheet.
class DocumentTitle extends StatelessWidget {
  const DocumentTitle(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: DocumentStyle.titleBelow),
      child: Text(text, style: DocumentStyle.of(context).title),
    );
  }
}
