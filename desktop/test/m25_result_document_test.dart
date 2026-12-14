// M25 R1–R3 (docs/milestones/M25.criteria.md): the result approval as a document. Wide:
// the screenshot's sheet left, the document in the middle, the actions right, the side
// sheets staying in view while the document scrolls. Narrower: one column, screenshot,
// document, actions. The report's headings map to the document's heading sizes.
// M58 A1 (docs/milestones/M58.criteria.md): one window: the actions on the glass pane on the
// left, the document and then the screenshot's column in the white sheet; side by side each
// scrolls on its own, else the screenshot under the document.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_screenshot_test.dart' show png, settleImages;
import 'fake_engine_client.dart';

const shotKey = Key('result-shot-sheet');
const docKey = Key('result-document');
const actionsKey = Key('result-actions');

/// A long report: headings, paragraphs, a list and code, about 5 000 characters.
String longReport() {
  final b = StringBuffer('Built the gym log.\n\n# What was built\n\n');
  for (var i = 0; i < 34; i++) {
    b.write('Paragraph $i says what the builder did on this part of the app, in plain words '
        'and at some length, so the report runs long. ');
    b.write('It ends here.\n\n');
    if (i % 6 == 0) b.write('## Part $i\n\n- one thing\n- another thing\n\n`code $i`\n\n');
  }
  return b.toString();
}

ResultPending result({
  bool screenshot = true,
  String? report,
  int checks = 4,
  int findings = 2,
}) => ResultPending.fromJson({
  'kind': 'result',
  'target': 'flutter-android',
  'build': {'summary': report ?? 'Built the gym log.\n\n# Done\n\nIt works.'},
  'checks': {
    'round': 1,
    'passed': false,
    if (screenshot) 'screenshot': 'artifacts/r/screenshot-r1.png',
    'items': [
      for (var i = 0; i < checks; i++)
        {'name': 'check-$i', 'passed': i.isEven, 'detail': i.isEven ? '' : 'failed in step $i'},
    ],
  },
  'criteria': [
    {'id': 'c01', 'says': 'Adding a set shows it', 'steps': <Object>[], 'expect': <Object>[]},
  ],
  'findings': [
    for (var i = 0; i < findings; i++)
      {'rule_id': 'R-00$i', 'what': 'Finding $i', 'reason': 'Reason $i.', 'group': i.isEven ? 'taste' : 'house'},
  ],
  'overridden': [
    {'rule_id': 'R-100', 'principle': 'Always show labels', 'why': 'The spec asks for icons.'},
  ],
  'assumptions': ['Kilograms.'],
  'cost': {'known_usd': 0.42, 'unknown_calls': 0},
});

Future<void> pumpDoc(
  WidgetTester tester,
  double width,
  ResultPending r, {
  double height = 1200,
}) async {
  tester.view.physicalSize = Size(width, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient()..screenshots['r1/1'] = png;
  await tester.pumpWidget(
    MaterialApp(
      home: ApproveResultScreen(
        client: fake,
        runId: 'r1',
        result: r,
        appTitle: 'Gym log',
        tryOnDevice: const Text('Try it on a device', key: Key('try-here')),
      ),
    ),
  );
  await tester.pumpAndSettle();
  await settleImages(tester);
}

Rect rectOf(WidgetTester tester, Key key) => tester.getRect(find.byKey(key));

bool inside(Rect outer, Rect inner) =>
    inner.left >= outer.left - 0.5 &&
    inner.right <= outer.right + 0.5 &&
    inner.top >= outer.top - 0.5 &&
    inner.bottom <= outer.bottom + 0.5;

TextStyle rendered(WidgetTester tester, String text) => tester
    .widget<RichText>(
      find.byWidgetPredicate((w) => w is RichText && w.text.toPlainText() == text),
    )
    .text
    .style!;

void main() {
  testWidgets('R1 at 1920: actions on the glass left, document middle, screenshot right', (tester) async {
    await pumpDoc(tester, 1920, result());
    final shot = rectOf(tester, shotKey);
    final doc = rectOf(tester, docKey);
    final actions = rectOf(tester, actionsKey);
    expect(shot.width, lessThanOrEqualTo(360));
    expect(doc.width, lessThanOrEqualTo(760));
    expect(doc.width, greaterThan(560));
    expect(actions.width, 360, reason: "the glass pane, Runs' width");
    expect(actions.right, lessThanOrEqualTo(doc.left));
    expect(doc.right, lessThan(shot.left));
    expect(shot.top, closeTo(doc.top, 1));

    expect(inside(shot, rectOf(tester, const Key('phone-frame'))), isTrue);
    for (final key in ['try-here', 'cost', 'accept', 'correction', 'reason', 'correct']) {
      expect(inside(actions, rectOf(tester, Key(key))), isTrue, reason: key);
    }
    for (final key in ['result-title', 'result-details', 'criteria-tests']) {
      expect(find.descendant(of: find.byKey(docKey), matching: find.byKey(Key(key))), findsOneWidget,
          reason: key);
    }
    for (final text in ['Finding 0', 'Kilograms.', 'Adding a set shows it', 'R-100: Always show labels']) {
      expect(find.descendant(of: find.byKey(docKey), matching: find.textContaining(text)), findsWidgets,
          reason: text);
    }
    expect(find.text('Approve the result: Gym log'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('R1 the side sheets stay in view while the document scrolls', (tester) async {
    await pumpDoc(tester, 1920, result(report: longReport(), checks: 12, findings: 6));
    final accept = rectOf(tester, const Key('accept')).top;
    final frame = rectOf(tester, const Key('phone-frame')).top;
    final title = rectOf(tester, const Key('result-title')).top;
    final doc = rectOf(tester, docKey);
    await tester.dragFrom(Offset(doc.center.dx, 600), const Offset(0, -800));
    await tester.pumpAndSettle();
    expect(rectOf(tester, const Key('result-title')).top, lessThan(title - 400), reason: 'it scrolled');
    expect(rectOf(tester, const Key('accept')).top, accept);
    expect(rectOf(tester, const Key('phone-frame')).top, frame);
  });

  for (final width in [1100.0, 600.0]) {
    testWidgets('R2 at $width: the actions on the glass, the document then the screenshot in one column; '
        'nothing overflows', (tester) async {
      await pumpDoc(tester, width, result(report: longReport(), checks: 12, findings: 6));
      expect(longReport().length, greaterThan(5000));
      final doc = rectOf(tester, docKey);
      final actions = rectOf(tester, actionsKey);
      expect(actions.right, lessThanOrEqualTo(doc.left));
      expect(doc.width, lessThanOrEqualTo(760));
      // The screenshot's column is under the document, as wide.
      final column = rectOf(tester, const Key('result-shot-column'));
      expect(column.top, greaterThanOrEqualTo(doc.bottom));
      expect(column.left, closeTo(doc.left, 1));
      await tester.scrollUntilVisible(find.byKey(const Key('correct')), 400,
          scrollable: find.descendant(of: find.byKey(actionsKey), matching: find.byType(Scrollable)).first);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('R2 without a screenshot: no screenshot area, nothing else moves', (tester) async {
    await pumpDoc(tester, 1920, result());
    final doc = rectOf(tester, docKey);
    final actions = rectOf(tester, actionsKey);
    await tester.pumpWidget(const SizedBox());
    await pumpDoc(tester, 1920, result(screenshot: false));
    expect(find.byKey(shotKey), findsNothing);
    expect(rectOf(tester, docKey), doc);
    expect(rectOf(tester, actionsKey), actions);

    await tester.pumpWidget(const SizedBox());
    await pumpDoc(tester, 600, result(screenshot: false));
    expect(find.byKey(shotKey), findsNothing);
    expect(rectOf(tester, actionsKey).right, lessThanOrEqualTo(rectOf(tester, docKey).left));
    expect(tester.takeException(), isNull);
  });

  testWidgets('R3 report headings map to the document sizes; paragraphs, lists, code', (tester) async {
    await pumpDoc(
      tester,
      1920,
      result(
        report: 'Built it.\n\n# Top\n\n## Middle\n\n### Low\n\nPara one.\n\nPara two.\n\n'
            '- an item\n\nRun `flutter test` now.\n\n```\nfenced code\n```\n',
      ),
    );
    final style = DocumentStyle(Theme.of(tester.element(find.byKey(docKey))));
    final body = style.body.fontSize!;
    final title = rendered(tester, 'Approve the result: Gym log').fontSize!;
    expect(title, DocumentStyle.titleSize);
    expect(rendered(tester, 'Top').fontSize, DocumentStyle.headingSize);
    for (final h in ['Middle', 'Low']) {
      final size = rendered(tester, h).fontSize!;
      expect(size, lessThan(DocumentStyle.headingSize), reason: h);
      expect(size, greaterThanOrEqualTo(body), reason: h);
      expect(rendered(tester, h).fontWeight, FontWeight.w700, reason: h);
    }
    expect(rendered(tester, 'Para one.').fontSize, body);
    // A heading in the document's own sections uses the same heading style.
    expect(rendered(tester, "The builder's assumptions").fontSize, DocumentStyle.headingSize);

    final one = tester.getRect(find.text('Para one.', findRichText: true));
    final two = tester.getRect(find.text('Para two.', findRichText: true));
    expect(two.top - one.bottom, greaterThanOrEqualTo(DocumentStyle.paragraph));
    final item = tester.getRect(find.text('an item', findRichText: true));
    expect(item.left, greaterThan(one.left + 16), reason: 'lists are indented');

    final fenced = rendered(tester, 'fenced code');
    expect(fenced.fontFamily, 'monospace');
    expect(fenced.fontSize, body);
    final para = tester.widget<RichText>(find.byWidgetPredicate(
        (w) => w is RichText && w.text.toPlainText() == 'Run flutter test now.'));
    TextSpan? code;
    para.text.visitChildren((s) {
      if (s is TextSpan && s.text == 'flutter test') code = s;
      return code == null;
    });
    expect(code!.style!.fontFamily, 'monospace');
    expect(code!.style!.fontSize ?? para.text.style!.fontSize, body);
  });
}
