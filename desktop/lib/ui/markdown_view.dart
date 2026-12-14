import 'package:material_ui/material_ui.dart';

/// Renders the Markdown used in builder reports. Links and images are plain text.
class MarkdownView extends StatefulWidget {
  const MarkdownView(
    this.data, {
    super.key,
    required this.bodyStyle,
    this.stopAtLine,
    this.openingParagraphPrefix = '',
    this.headingStyles,
    this.codeStyle,
    this.paragraphSpacing = 8,
    this.listItemSpacing = 4,
    this.listIndent = 0,
    this.headingSpaceAbove = 0,
  });

  final String data;
  final TextStyle bodyStyle;

  /// M25 R3: the styles of `#`, `##` and `###`, in that order; null: sizes 23, 20, 17, bold.
  final List<TextStyle>? headingStyles;

  /// The style of code, inline and in blocks; null: the body in a mono font.
  final TextStyle? codeStyle;

  /// Space after a paragraph, a heading or a code block; after a list item.
  final double paragraphSpacing;
  final double listItemSpacing;

  /// How far a list's items start from the text's edge; a nested item 24 more.
  final double listIndent;

  /// Extra space above a heading that follows other blocks.
  final double headingSpaceAbove;

  /// Adds a label before the first block, inline if it is a paragraph.
  final String openingParagraphPrefix;

  /// Stops before this line after trimming and ignoring case, except within a closed code block.
  final String? stopAtLine;

  @override
  State<MarkdownView> createState() => _MarkdownViewState();
}

class _MarkdownViewState extends State<MarkdownView> {
  static final _fence = RegExp(r'^(?:`{3,}|~{3,})');
  static final _heading = RegExp(r'^(#{1,3})[ \t]+(.+)$');
  static final _listItem = RegExp(r'^([ \t]*)([-*]|[0-9]{1,9}\.)[ \t]+(.+)$');
  static final _inlineToken = RegExp(r'`+|\*+|!?\[([^\[\]]*)\]\(');
  static final _softBreak = RegExp(r'[ \t]*\n[ \t]*');
  static const _codeStyle = TextStyle(fontFamily: 'monospace');
  static const _emphasisStyles = {
    '*': TextStyle(fontStyle: FontStyle.italic),
    '**': TextStyle(fontWeight: FontWeight.bold),
    '***': TextStyle(fontWeight: FontWeight.bold, fontStyle: FontStyle.italic),
  };

  late (List<TextSpan>?, List<Widget>) _report;

  @override
  void initState() {
    super.initState();
    _report = _parse(widget.data, widget.stopAtLine, _Look.of(widget));
  }

  @override
  void didUpdateWidget(MarkdownView oldWidget) {
    super.didUpdateWidget(oldWidget);
    final look = _Look.of(widget);
    if (widget.data != oldWidget.data ||
        widget.stopAtLine != oldWidget.stopAtLine ||
        look != _Look.of(oldWidget)) {
      _report = _parse(widget.data, widget.stopAtLine, look);
    }
  }

  @override
  Widget build(BuildContext context) {
    final (openingParagraph, blocks) = _report;
    final prefix = widget.openingParagraphPrefix;
    return DefaultTextStyle.merge(
      style: widget.bodyStyle,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (openingParagraph != null)
            _block(
              Text.rich(TextSpan(text: prefix, children: openingParagraph)),
              spaceAfter: widget.paragraphSpacing,
            )
          else if (blocks.isNotEmpty && prefix.isNotEmpty)
            _block(Text(prefix.trimRight()), spaceAfter: widget.paragraphSpacing),
          ...blocks,
        ],
      ),
    );
  }

  static Padding _block(Widget child, {double spaceAfter = 8}) => Padding(
    padding: EdgeInsets.only(bottom: spaceAfter),
    child: child,
  );

  static (List<TextSpan>?, List<Widget>) _parse(String data, String? stopAtLine, _Look look) {
    final codeStyle = look.code ?? _codeStyle;
    final space = look.paragraph;
    List<TextSpan> inline(String text) => _inline(text, codeStyle);
    final lines = data.split(RegExp(r'\r\n?|\n'));
    final stop = stopAtLine?.trim().toLowerCase();
    bool isStopLine(String trimmed) => stop != null && trimmed.toLowerCase() == stop;

    final blocks = <Widget>[];
    final paragraph = <String>[];
    List<TextSpan>? openingParagraph;

    void endParagraph() {
      if (paragraph.isEmpty) return;
      final spans = inline(paragraph.join('\n').trim());
      if (blocks.isEmpty && openingParagraph == null) {
        openingParagraph = spans;
      } else {
        blocks.add(_block(Text.rich(TextSpan(children: spans)), spaceAfter: space));
      }
      paragraph.clear();
    }

    for (var i = 0; i < lines.length; i++) {
      final line = lines[i];
      final trimmed = line.trim();
      if (isStopLine(trimmed)) break;

      final fence = _opensFence(trimmed);
      final heading = _heading.firstMatch(trimmed);
      final item = _listItem.firstMatch(line);
      if (trimmed.isEmpty || fence != null || heading != null || item != null) {
        endParagraph();
      }

      if (fence != null) {
        final start = i;
        // A stop line inside the fence only counts if the fence never closes.
        int? stopInFence;
        while (++i < lines.length) {
          final candidate = lines[i].trim();
          if (_closesFence(candidate, fence)) break;
          if (stopInFence == null && isStopLine(candidate)) stopInFence = i;
        }
        final closed = i < lines.length;
        final end = closed ? i : stopInFence ?? i;
        // Keep the opening line too if the block never closes.
        final code = lines.sublist(closed ? start + 1 : start, end);
        blocks.add(_block(Text(code.join('\n'), style: codeStyle), spaceAfter: space));
      } else if (heading != null) {
        final level = heading.group(1)!.length;
        final above = blocks.isEmpty && openingParagraph == null ? 0.0 : look.headingAbove;
        blocks.add(
          Padding(
            padding: EdgeInsets.only(top: above),
            child: _block(
              Semantics(
                header: true,
                child: Text.rich(
                  TextSpan(children: inline(heading.group(2)!)),
                  style: look.headings?[level - 1] ??
                      TextStyle(fontSize: 26.0 - 3 * level, fontWeight: FontWeight.bold),
                ),
              ),
              spaceAfter: space,
            ),
          ),
        );
      } else if (item != null) {
        final indent = item.group(1)!;
        final nested = indent.length >= 2 || indent.contains('\t');
        final marker = item.group(2)!;
        blocks.add(
          _block(
            Padding(
              padding: EdgeInsetsDirectional.only(start: look.indent + (nested ? 24 : 0)),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(marker.endsWith('.') ? marker : '•'),
                  const SizedBox(width: 8),
                  Expanded(child: Text.rich(TextSpan(children: inline(item.group(3)!)))),
                ],
              ),
            ),
            spaceAfter: look.item,
          ),
        );
      } else if (trimmed.isNotEmpty) {
        paragraph.add(line);
      }
    }
    endParagraph();
    return (openingParagraph, blocks);
  }

  static String? _opensFence(String trimmed) {
    final match = _fence.firstMatch(trimmed);
    if (match == null) return null;
    final marker = match.group(0)!;
    if (marker.startsWith('`') && trimmed.contains('`', match.end)) return null;
    return marker;
  }

  static bool _closesFence(String trimmed, String opening) {
    final match = _fence.firstMatch(trimmed);
    return match != null && match.end == trimmed.length && trimmed.startsWith(opening);
  }

  static List<TextSpan> _inline(String text, TextStyle codeStyle) {
    var spans = <TextSpan>[];
    // Keep the parent spans until a matching emphasis marker is found.
    final emphasis = <(String, List<TextSpan>)>[];
    var offset = 0;

    void addPlain(String text) => spans.add(TextSpan(text: text.replaceAll(_softBreak, ' ')));

    for (final token in _inlineToken.allMatches(text)) {
      if (token.start < offset) continue;
      if (offset < token.start) addPlain(text.substring(offset, token.start));
      offset = token.end;

      final marker = token.group(0)!;
      final label = token.group(1);
      if (label != null) {
        final end = _linkEnd(text, offset);
        if (end != null) {
          spans.addAll(_inline(label, codeStyle));
          offset = end + 1;
          continue;
        }
      } else if (marker.startsWith('`')) {
        final end = _codeEnd(text, offset, marker.length);
        if (end != null) {
          spans.add(TextSpan(text: text.substring(offset, end), style: codeStyle));
          offset = end + marker.length;
          continue;
        }
      } else if (_emphasisStyles.containsKey(marker)) {
        final canClose = token.start > 0 && text[token.start - 1].trim().isNotEmpty;
        final canOpen = offset < text.length && text[offset].trim().isNotEmpty;
        if (canClose && emphasis.isNotEmpty && emphasis.last.$1 == marker) {
          final (_, parent) = emphasis.removeLast();
          parent.add(TextSpan(style: _emphasisStyles[marker], children: spans));
          spans = parent;
          continue;
        }
        if (canOpen && !emphasis.any((entry) => entry.$1 == marker)) {
          emphasis.add((marker, spans));
          spans = [];
          continue;
        }
      }
      spans.add(TextSpan(text: marker));
    }
    if (offset < text.length) addPlain(text.substring(offset));
    while (emphasis.isNotEmpty) {
      final (marker, parent) = emphasis.removeLast();
      parent.add(TextSpan(text: marker));
      parent.addAll(spans);
      spans = parent;
    }
    return spans;
  }

  static int? _codeEnd(String text, int offset, int markerLength) {
    var start = text.indexOf('`', offset);
    while (start != -1) {
      var end = start + 1;
      while (end < text.length && text[end] == '`') {
        end++;
      }
      if (end - start == markerLength) return start;
      start = text.indexOf('`', end);
    }
    return null;
  }

  static int? _linkEnd(String text, int offset) {
    var depth = 1;
    for (var i = offset; i < text.length; i++) {
      if (text[i] == '(') depth++;
      if (text[i] == ')') depth--;
      if (depth == 0) return i;
    }
    return null;
  }
}

/// What the parse depends on besides the text: a new look parses again, the same one keeps
/// the parsed spans (typing in the result's correction box must not re-parse the report).
class _Look {
  const _Look(this.headings, this.code, this.paragraph, this.item, this.indent, this.headingAbove);

  factory _Look.of(MarkdownView w) => _Look(
    w.headingStyles,
    w.codeStyle,
    w.paragraphSpacing,
    w.listItemSpacing,
    w.listIndent,
    w.headingSpaceAbove,
  );

  final List<TextStyle>? headings;
  final TextStyle? code;
  final double paragraph, item, indent, headingAbove;

  @override
  bool operator ==(Object other) =>
      other is _Look &&
      _sameList(headings, other.headings) &&
      code == other.code &&
      paragraph == other.paragraph &&
      item == other.item &&
      indent == other.indent &&
      headingAbove == other.headingAbove;

  static bool _sameList(List<TextStyle>? a, List<TextStyle>? b) {
    if (a == null || b == null) return a == b;
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i] != b[i]) return false;
    }
    return true;
  }

  @override
  int get hashCode => Object.hash(
    headings == null ? null : Object.hashAll(headings!),
    code,
    paragraph,
    item,
    indent,
    headingAbove,
  );
}
