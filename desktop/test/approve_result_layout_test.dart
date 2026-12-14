import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_screenshot_test.dart' show png, settleImages;
import 'fake_engine_client.dart';

const unseen = ['Individual tool calls.', 'Commands from the builder.'];
const unseenTitle = 'What App Factory could not see (2)';

Future<void> pumpReadingPage(
  WidgetTester tester, {
  double width = 1920,
  String report = 'The page is ready.\n\n- Added a search field.',
  List<String> assumptions = const ['One page is enough.'],
  bool withScreenshot = false,
  Widget? tryOnDevice,
  Widget? iconEditor,
}) async {
  tester.view.physicalSize = Size(width, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final client = FakeEngineClient();
  if (withScreenshot) client.screenshots['reading/1'] = png;
  final result = ResultPending.fromJson({
    'kind': 'result',
    'build': {
      'summary': report,
      'outside': {'builder': 'opencode', 'unseen': unseen},
    },
    'checks': {
      'passed': false,
      if (withScreenshot) ...{'round': 1, 'screenshot': 'artifacts/r/screenshot-r1.png'},
      'items': [
        {'name': 'page-opens', 'passed': true},
        {'name': 'title-exists', 'passed': false, 'detail': 'missing title'},
        {'name': 'criterion:c01', 'passed': true},
      ],
    },
    'criteria': [
      {'id': 'c01', 'says': 'Search finds a match.'},
    ],
    'findings': [
      {'rule_id': 'R-007', 'what': 'Missing heading', 'reason': 'Say what the page is for.'},
    ],
    'overridden': [
      {'rule_id': 'R-008', 'principle': 'Always show labels', 'why': 'The spec asks for an icon.'},
    ],
    'assumptions': assumptions,
    'cost': {'known_usd': 0.42, 'unknown_calls': 0},
  });
  await tester.pumpWidget(
    MaterialApp(
      theme: ThemeData.dark(),
      home: ApproveResultScreen(
        client: client,
        runId: 'reading',
        result: result,
        tryOnDevice: tryOnDevice,
        iconEditor: iconEditor,
      ),
    ),
  );
  await tester.pumpAndSettle();
  if (withScreenshot) await settleImages(tester);
}

void main() {
  // M25 R1/R2 replaced M18's single 720 px reading column: the text column is the
  // document sheet's. M58 A1 (docs/milestones/M58.criteria.md): one window, the actions on
  // the glass pane on the left with the page's header (back arrow, names) at its top; in the
  // white sheet the document (760 at 1920; the sheet's width less its 2 × 24 margin at 600)
  // and the screenshot's column right of it, or under it when both do not fit.
  for (final (width, contentWidth) in [(1920.0, 760.0), (600.0, 264.0)]) {
    testWidgets('R1 the reading column at $width beside the glass pane, the header on the glass', (tester) async {
      await pumpReadingPage(tester, width: width, withScreenshot: true);
      final pane = tester.getRect(find.byKey(actionsKey));
      final header = tester.getRect(find.byKey(const Key('approval-header')));
      expect(header.top, greaterThanOrEqualTo(pane.top));
      expect(header.right, lessThanOrEqualTo(pane.right));
      expect(find.descendant(of: find.byKey(actionsKey), matching: find.byKey(const Key('page-header'))), findsOneWidget);

      final report = find.text('Build: The page is ready.', findRichText: true);
      final text = tester.getRect(find.byKey(const Key('result-document')));
      expect(text.width, contentWidth);
      expect(text.left, greaterThanOrEqualTo(pane.right));
      expect(tester.getTopLeft(report).dx, text.left);
      final shotArea = tester.getRect(find.byKey(const Key('result-shot-column')));
      for (final (section, area) in [
        (find.byKey(const Key('web-frame')), shotArea),
        (find.byType(RawImage), shotArea),
        (find.text('Review findings left (1)'), text),
        (find.ancestor(of: find.text('Missing heading'), matching: find.byType(ListTile)), text),
      ]) {
        final bounds = tester.getRect(section);
        expect(bounds.width, greaterThan(0));
        expect(bounds.left, greaterThanOrEqualTo(area.left));
        expect(bounds.right, lessThanOrEqualTo(area.right));
      }
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('R2 Accept and Correct use their natural width', (tester) async {
    await pumpReadingPage(tester);
    for (final key in ['accept', 'correct']) {
      final button = find.byKey(Key(key));
      await tester.ensureVisible(button);
      expect(tester.getSize(button).width, lessThan(300));
    }
  });

  testWidgets('R5 the report ends at its Assumptions line and each assumption appears once', (
    tester,
  ) async {
    await pumpReadingPage(
      tester,
      report:
          'Built the page.\n\n'
          '```text\nAssumptions:\nThis line is an example in code.\n```\n\n'
          'The checks ran.\n\nAssumptions:\n'
          '- One page is enough.\n- Search ignores case.\nA hidden last line.',
      assumptions: ['One page is enough.', 'Search ignores case.'],
    );
    expect(find.textContaining('A hidden last line.', findRichText: true), findsNothing);
    expect(
      find.textContaining('This line is an example in code.', findRichText: true),
      findsOneWidget,
    );
    expect(find.text('The checks ran.', findRichText: true), findsOneWidget);
    for (final assumption in ['One page is enough.', 'Search ignores case.']) {
      expect(find.textContaining(assumption, findRichText: true), findsOneWidget);
      expect(find.text('• $assumption'), findsOneWidget);
    }
  });

  for (final marker in ['ASSUMPTIONS:', 'assumptions:']) {
    testWidgets('the report ends at $marker', (tester) async {
      await pumpReadingPage(tester, report: 'Built the page.\n\n  $marker  \n- Hidden assumption.');

      expect(find.text('Build: Built the page.', findRichText: true), findsOneWidget);
      expect(find.textContaining(marker, findRichText: true), findsNothing);
      expect(find.textContaining('Hidden assumption.', findRichText: true), findsNothing);
      expect(find.text('• One page is enough.'), findsOneWidget);
    });
  }

  for (final (report, firstBlock) in [('# Summary\n\ntext', 'Summary'), ('- item', 'item')]) {
    testWidgets('the Build label appears before an opening $firstBlock block', (tester) async {
      await pumpReadingPage(tester, report: report);

      final label = find.text('Build:');
      final block = find.text(firstBlock, findRichText: true);
      expect(label, findsOneWidget);
      expect(block, findsOneWidget);
      expect(tester.getRect(label).bottom, lessThanOrEqualTo(tester.getRect(block).top));
    });
  }

  testWidgets('an empty report leaves the review page usable', (tester) async {
    await pumpReadingPage(tester, report: '');

    expect(find.textContaining('Build:', findRichText: true), findsNothing);
    expect(find.text('Review findings left (1)'), findsOneWidget);
    expect(find.byKey(const Key('correction')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('typing corrections reuses the parsed report spans', (tester) async {
    await pumpReadingPage(tester, report: 'Report with **emphasis**.');

    InlineSpan emphasis() {
      final paragraph = tester.widget<Text>(
        find.byWidgetPredicate(
          (widget) =>
              widget is Text && widget.textSpan?.toPlainText() == 'Build: Report with emphasis.',
        ),
      );
      return (paragraph.textSpan! as TextSpan).children!.singleWhere(
        (span) => span.toPlainText() == 'emphasis',
      );
    }

    final parsed = emphasis();
    for (final draft in ['a', 'ab']) {
      await tester.enterText(find.byKey(const Key('correction')), draft);
      await tester.pump();
      expect(emphasis(), same(parsed));
    }
  });

  testWidgets('R6 the unseen section starts closed, counts its lines, and opens', (tester) async {
    await pumpReadingPage(tester);
    for (final line in unseen) {
      expect(find.text('• $line'), findsNothing);
    }
    final title = find.text(unseenTitle);
    expect(title, findsOneWidget);
    await tester.tap(title);
    await tester.pumpAndSettle();
    for (final line in unseen) {
      expect(find.text('• $line'), findsOneWidget);
    }
  });

  testWidgets('R7 paragraphs and list items share the same readable body metrics', (tester) async {
    await pumpReadingPage(tester);
    for (final title in [unseenTitle, 'Details']) {
      await tester.ensureVisible(find.text(title));
      await tester.tap(find.text(title));
      await tester.pumpAndSettle();
    }

    TextStyle renderedStyle(String text) => tester
        .widget<RichText>(
          find.byWidgetPredicate(
            (widget) => widget is RichText && widget.text.toPlainText() == text,
          ),
        )
        .text
        .style!;

    final paragraph = renderedStyle('Build: The page is ready.');
    expect(paragraph.fontSize, closeTo(15, 1));
    expect(paragraph.height, closeTo(1.5, 0.1));
    expect(paragraph.color, Theme.of(tester.element(find.byType(FactoryScaffold))).colorScheme.onSurface);
    for (final line in [
      'Added a search field.',
      'Built by OpenCode',
      '• Individual tool calls.',
      '✗ title-exists: missing title',
      '✓ Search finds a match.',
      'Missing heading',
      'rule R-007: Say what the page is for.',
      'R-008: Always show labels',
      'The spec asks for an icon.',
      '• One page is enough.',
      'Cost so far: \$0.42',
      '✓ page-opens',
    ]) {
      final style = renderedStyle(line);
      expect(style.fontSize, paragraph.fontSize, reason: line);
      expect(style.height, paragraph.height, reason: line);
    }
  });

  testWidgets('optional widgets sit in the screenshot\'s column and at the top of the actions', (
    tester,
  ) async {
    const leadingKey = Key('title-leading');
    await pumpReadingPage(
      tester,
      iconEditor: const SizedBox(key: leadingKey, width: 96, height: 96),
      tryOnDevice: const Text('Try it on a device'),
    );

    final leading = tester.getRect(find.byKey(leadingKey));
    expect(leading.size, const Size(96, 96));
    // M27 R1 contradicts "before the title": the icon editor is in the screenshot's sheet
    // (M58 A1: right of the document).
    expect(find.descendant(of: find.byKey(shotSheetKey), matching: find.byKey(leadingKey)), findsOneWidget);
    expect(leading.left, greaterThan(tester.getRect(find.byKey(documentKey)).right));
    // M25 R1: Try it on a device moved from between the criteria and the findings to the
    // top of the action sheet, above Accept.
    double top(String text) => tester.getTopLeft(find.text(text)).dy;
    expect(find.descendant(of: find.byKey(const Key('result-actions')), matching: find.text('Try it on a device')),
        findsOneWidget);
    expect(top('Try it on a device'), lessThan(tester.getTopLeft(find.byKey(const Key('accept'))).dy));
  });
}
