import 'package:app_factory_desktop/ui/markdown_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_layout_test.dart' show pumpReadingPage;

Iterable<TextSpan> textSpans(TextSpan span) sync* {
  yield span;
  for (final child in span.children ?? const <InlineSpan>[]) {
    if (child is TextSpan) yield* textSpans(child);
  }
}

void main() {
  testWidgets('R3 renders headings, paragraphs, inline styles, lists and literal code', (
    tester,
  ) async {
    await pumpReadingPage(
      tester,
      report: '''# Build report
## What changed
### Search

The **search** is *fast* and uses `  **x** - *y*  `.
It works offline.

- First bullet
  * Nested bullet
* Second bullet
3. First numbered item
   1. Nested numbered item
4. Second numbered item

```dart
  **literal**
- `code`

```
The end.''',
    );

    final rendered = tester.widgetList<RichText>(find.byType(RichText));
    InlineSpan line(String text) => rendered.singleWhere((w) => w.text.toPlainText() == text).text;

    final paragraph = line('The search is fast and uses   **x** - *y*  . It works offline.');
    final runs = textSpans(paragraph as TextSpan);
    final fontSizes = [
      'Build report',
      'What changed',
      'Search',
      'The end.',
    ].map((text) => line(text).style!.fontSize!).toList();
    expect(fontSizes, orderedEquals([...fontSizes]..sort((a, b) => b.compareTo(a))));
    expect(fontSizes.toSet(), hasLength(4));
    expect(
      runs.any(
        (span) => span.toPlainText() == 'search' && span.style?.fontWeight == FontWeight.bold,
      ),
      isTrue,
    );
    expect(
      runs.any((span) => span.toPlainText() == 'fast' && span.style?.fontStyle == FontStyle.italic),
      isTrue,
    );
    expect(
      runs.singleWhere((span) => span.text == '  **x** - *y*  ').style!.fontFamily,
      'monospace',
    );
    expect(line('  **literal**\n- `code`\n').style!.fontFamily, 'monospace');

    double left(String text) => tester.getTopLeft(find.text(text, findRichText: true)).dx;
    expect(left('Nested bullet'), greaterThan(left('First bullet')));
    expect(left('First bullet'), left('Second bullet'));
    expect(left('Nested numbered item'), greaterThan(left('First numbered item')));
    expect(left('First numbered item'), left('Second numbered item'));
    for (final marker in ['3.', '4.', '1.']) {
      expect(find.text(marker, findRichText: true), findsOneWidget);
    }
    final prose = rendered
        .map((w) => w.text.toPlainText())
        .where((text) => !{paragraph.toPlainText(), '  **literal**\n- `code`\n'}.contains(text));
    expect(prose, everyElement(isNot(matches(RegExp(r'\*\*|`|^[-*] ')))));
  });

  testWidgets('R3 links and images show their labels as plain text with no URL loading', (
    tester,
  ) async {
    await pumpReadingPage(
      tester,
      report:
          'Read [the guide](https://example.invalid/guide) and '
          'see ![the chart](https://example.invalid/chart(v2).png).',
    );
    final labels = find.text('Build: Read the guide and see the chart.', findRichText: true);
    expect(labels, findsOneWidget);
    await tester.tap(labels);
    await tester.pumpAndSettle();
    expect(find.textContaining('https://', findRichText: true), findsNothing);
    expect(find.byType(Image), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('R4 keeps unclosed markup and a 5000-character line at narrow width', (tester) async {
    final longLine = 'x' * 5000;
    const unclosedBold = 'An **unfinished phrase.';
    const unclosedFence = '```dart\n  - **kept** `exactly`';
    await pumpReadingPage(
      tester,
      width: 600,
      report: '$unclosedBold\n\n$longLine\n\n$unclosedFence',
    );
    expect(tester.takeException(), isNull);
    for (final text in ['Build: $unclosedBold', longLine, unclosedFence]) {
      expect(find.text(text, findRichText: true), findsOneWidget);
    }
  });

  testWidgets('an unclosed fence stops before the assumptions section', (tester) async {
    await pumpReadingPage(
      tester,
      report: 'Built the page.\n\n```dart\n  **kept**\nAssumptions:\n- Hidden assumption.',
    );

    expect(find.textContaining('**kept**', findRichText: true), findsOneWidget);
    expect(find.textContaining('Assumptions:', findRichText: true), findsNothing);
    expect(find.textContaining('Hidden assumption.', findRichText: true), findsNothing);
  });

  testWidgets('a backtick run followed by more backticks on its line stays inline', (tester) async {
    await pumpReadingPage(tester, report: '```inline``` text');

    expect(find.text('Build: inline text', findRichText: true), findsOneWidget);
    expect(find.textContaining('```', findRichText: true), findsNothing);
  });

  testWidgets('a line break in a link label renders as a space and hides the URL', (tester) async {
    await pumpReadingPage(tester, report: 'Read [long\ntext](http://u).');

    expect(find.text('Build: Read long text.', findRichText: true), findsOneWidget);
    expect(find.textContaining('http://u', findRichText: true), findsNothing);
  });

  for (final (label, indent) in [('four spaces', '    '), ('a tab', '\t')]) {
    testWidgets('a fence under a list item with $label keeps its markup literal', (tester) async {
      await pumpReadingPage(tester, report: '- item\n$indent```\n$indent**x**\n$indent```');

      expect(find.text('item', findRichText: true), findsOneWidget);
      expect(find.text('$indent**x**', findRichText: true), findsOneWidget);
      expect(find.textContaining('```', findRichText: true), findsNothing);
    });
  }

  testWidgets('CRLF reports preserve code lines and stop at the assumptions section', (
    tester,
  ) async {
    await pumpReadingPage(
      tester,
      report:
          'First line\r\ncontinues.\r\n\r\n```\r\n**x**\r\n- y\r\n```\r\n'
          'Assumptions:\r\n- Hidden assumption.',
    );

    expect(find.text('Build: First line continues.', findRichText: true), findsOneWidget);
    expect(find.text('**x**\n- y', findRichText: true), findsOneWidget);
    expect(find.textContaining('Hidden assumption.', findRichText: true), findsNothing);
  });

  testWidgets('a 12000-character report renders at narrow width', (tester) async {
    final report = 'x' * 12000;
    await pumpReadingPage(tester, width: 600, report: report);

    expect(find.text('Build: $report', findRichText: true), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('MarkdownView refreshes the parsed report when text or stopAtLine changes', (
    tester,
  ) async {
    Future<void> pump(String data, String stopAtLine) => tester.pumpWidget(
      MaterialApp(
        home: MarkdownView(data, bodyStyle: const TextStyle(), stopAtLine: stopAtLine),
      ),
    );

    await pump('First.\n\nStop\n\nMore.', 'Stop');
    expect(find.text('First.', findRichText: true), findsOneWidget);
    expect(find.text('More.', findRichText: true), findsNothing);

    await pump('Second.\n\nStop\n\nMore.', 'Stop');
    expect(find.text('First.', findRichText: true), findsNothing);
    expect(find.text('Second.', findRichText: true), findsOneWidget);
    expect(find.text('More.', findRichText: true), findsNothing);

    await pump('Second.\n\nStop\n\nMore.', 'Different stop');
    expect(find.text('More.', findRichText: true), findsOneWidget);
  });
}
