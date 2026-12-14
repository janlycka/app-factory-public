// M59 (Jan): "the word document textedit should add some extra paragraph distance: so if I make a
// newline by pressing enter, it should leave more space than a line continuation would to clearly
// mark a paragraph". Enter starts a paragraph: it writes a blank line ("\n\n", a paragraph in
// Markdown too), and that blank line is drawn low, so a paragraph gap is about half a line rather
// than a whole empty one. Shift+Enter writes a plain line break inside the paragraph.
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

/// A text controller that draws each blank line between paragraphs at [gapFactor] of the text's
/// size, so a paragraph gap is visible but smaller than an empty line.
class ParagraphController extends TextEditingController {
  ParagraphController({super.text});

  /// The blank line's size against the text's: 0.5 leaves about half a line between paragraphs.
  static const gapFactor = 0.5;

  @override
  TextSpan buildTextSpan({required BuildContext context, TextStyle? style, required bool withComposing}) {
    // While an input method is composing, draw as usual (its underline needs the plain spans).
    if (withComposing && value.isComposingRangeValid) {
      return super.buildTextSpan(context: context, style: style, withComposing: withComposing);
    }
    final size = style?.fontSize ?? 14;
    final gap = (style ?? const TextStyle()).copyWith(fontSize: size * gapFactor, height: 1);
    final spans = <TextSpan>[];
    final t = text;
    var start = 0;
    for (var i = 0; i < t.length; i++) {
      // A newline right after a newline is a blank line: the paragraph gap.
      if (t[i] == '\n' && i > 0 && t[i - 1] == '\n') {
        if (i > start) spans.add(TextSpan(text: t.substring(start, i)));
        spans.add(TextSpan(text: '\n', style: gap));
        start = i + 1;
      }
    }
    if (start < t.length) spans.add(TextSpan(text: t.substring(start)));
    return TextSpan(style: style, children: spans);
  }

  /// Enter (without Shift, Ctrl or Alt) starts a paragraph: "\n\n" in place of the selection.
  /// For a [FocusNode.onKeyEvent]; Shift+Enter falls through to a plain line break.
  KeyEventResult onKey(FocusNode node, KeyEvent event) {
    if (event is KeyUpEvent) return KeyEventResult.ignored;
    final key = event.logicalKey;
    if (key != LogicalKeyboardKey.enter && key != LogicalKeyboardKey.numpadEnter) {
      return KeyEventResult.ignored;
    }
    final keys = HardwareKeyboard.instance;
    if (keys.isShiftPressed || keys.isControlPressed || keys.isAltPressed || keys.isMetaPressed) {
      return KeyEventResult.ignored;
    }
    final sel = selection.isValid ? selection : TextSelection.collapsed(offset: text.length);
    final before = text.substring(0, sel.start);
    // Right after a paragraph break, a second Enter adds nothing more than one blank line.
    final insert = before.endsWith('\n\n') ? '' : (before.endsWith('\n') ? '\n' : '\n\n');
    value = TextEditingValue(
      text: before + insert + text.substring(sel.end),
      selection: TextSelection.collapsed(offset: sel.start + insert.length),
    );
    return KeyEventResult.handled;
  }
}
