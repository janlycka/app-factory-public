// M22 (docs/milestones/M22.criteria.md): the spec approval reads like a document, on two
// pages: page 1 "The app" (the spec and the questions, Next), page 2 "The build" (layouts,
// rules, criteria, target, builder, Approve).
// D1: one body size for every non-heading text and field, on both pages.
// D2: one heading style, more space above than below; on each page one bigger title at the
//     top of the first sheet ("Todo", then "How it is built: Todo").
// D3: each sheet is lighter than the page, with an edge, inner margins of 48 px at 1920 and
//     24 px at 600, centred with at least 24 px of background around it.
// D4: page 1 without an overview is one sheet (O7), ending with Next and Reject; page 2 has
//     two sheets at 1920 (Layouts to checks; Build as to Approve, Reject, Back), each at most
//     760 wide, scrolling together.
// D5: one sheet per page at 1100 and 600, the same order, at most 760 wide and centred.
// M58 A1 (docs/milestones/M58.criteria.md): the page is one window (ApprovalWindow): the
// decision buttons, Build as, Builder and their warnings, and Back on a glass pane on the
// left; the document in the white sheet on the right, one column or two side by side. The
// tests below that named the old sheets' places now name the pane and the sheet.
// D6: the spec field has no border until focused, body font and line height, a body-size
//     note below; editing it still changes what Approve sends.
// D8: a 5,000-character spec, 12 criteria and a 300-character gap build and scroll on both
//     pages at 600, 1100 and 1920 without a layout exception.
// O7, O8: with an overview, page 1 shows the happy path, a TL;DR and the note on the left
//     and the big chart on the right (one column: after the questions); a tap on the happy
//     path scrolls the chart into view; without one, none of it.
// D9: Next and Back keep every edit and send nothing; Back shows page 1 at the top; the app
//     bar's arrow leaves the screen; an unanswered question does not block Next.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart' show MilkyGlass;
import 'package:app_factory_desktop/ui/spec_overview.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const leftKey = Key('spec-sheet-left');
const rightKey = Key('spec-sheet-right');
const singleKey = Key('spec-sheet-single');
const paneKey = Key('approval-pane');
const windowSheetKey = Key('approval-sheet');

Map<String, dynamic> criterion(String id, String says) => {
  'id': id,
  'says': says,
  'steps': [
    {'click': 'button.add'},
  ],
  'expect': [
    {'visible': 'ul li'},
  ],
};

Map<String, dynamic> layout(String name) => {
  'name': name,
  'why': 'Why $name',
  'boxes': [
    {'id': 'b01', 'role': 'heading', 'label': 'Title', 'col': 1, 'span': 12, 'row': 1, 'rows': 1},
    {'id': 'b02', 'role': 'list', 'label': 'Items', 'col': 1, 'span': 12, 'row': 2, 'rows': 3},
  ],
  'svg': '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
  'adjusted': false,
  'origin_rank': 1,
};

/// Every section the screen can show, so every heading and every kind of line is on it.
SpecPending fullSpec({
  String text = 'A small todo app.\n\nIt keeps a list.',
  int criteria = 3,
  String gap = 'who uses it',
  Map<String, dynamic>? overview,
}) => SpecPending.fromJson({
  'kind': 'spec',
  'spec': {
    'title': 'Todo',
    'said': ['a list of tasks'],
    'implied': ['tasks are saved'],
    'gaps': [gap],
    'text': text,
    'overview': ?overview,
    'overrides': [
      {'rule_id': 'demo-001', 'principle': 'Every page has a heading', 'why': 'The idea asks for none'},
    ],
    'criteria': [for (var i = 1; i <= criteria; i++) criterion('c$i', 'Criterion number $i holds')],
    'carried_ids': ['c1'],
    'criteria_dropped': [
      {'says': 'The button works', 'reason': 'cannot check'},
    ],
  },
  'questions': ['Who uses it?'],
  'layouts': [layout('Stacked'), layout('Top bar')],
  'adjusts_left': 2,
  'builders': [
    {'name': 'native', 'label': 'Built-in builder', 'available': true, 'warning': null},
    {'name': 'opencode', 'label': 'OpenCode', 'available': true, 'warning': 'Uses its own tools.'},
  ],
  'builder_default': 'opencode',
  'target': 'web-small',
  'targets': [
    {
      'name': 'web-small',
      'label': 'Small web page',
      'available': true,
      'missing': <String>[],
      'warning': null,
    },
    {
      'name': flutterTarget,
      'label': 'Android phone app',
      'available': true,
      'missing': <String>[],
      'warning': null,
    },
  ],
});

/// Page 1's headings, in order (no overview in this spec: no "The app at a glance").
const appHeadings = ['What your idea said', 'What it implies', 'Gaps', 'Spec', 'Questions'];

/// Page 2's headings, in order: the left sheet's three, then the right sheet's two.
const buildHeadings = [
  'Layouts',
  'This spec overrides these rules',
  'How the build is checked',
  'Build as',
  'Builder',
];

Future<FakeEngineClient> pumpAt(
  WidgetTester tester,
  double width, [
  SpecPending? spec,
  double height = 1200,
]) async {
  tester.view.physicalSize = Size(width, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  await tester.pumpWidget(
    MaterialApp(
      theme: ThemeData(colorSchemeSeed: Colors.indigo),
      home: ApproveSpecScreen(client: fake, runId: 'r1', spec: spec ?? fullSpec()),
    ),
  );
  await tester.pumpAndSettle();
  return fake;
}

ThemeData themeOf(WidgetTester tester) => Theme.of(tester.element(find.byType(ApproveSpecScreen)));

Finder sheets() => find.byWidgetPredicate((w) => w.key == leftKey || w.key == rightKey || w.key == singleKey);

/// M58 A1: the document's sheets and the glass pane: every text a reader sees.
Finder sheetsAndPane() => find.byWidgetPredicate(
    (w) => w.key == leftKey || w.key == rightKey || w.key == singleKey || w.key == paneKey);

bool under(WidgetTester tester, Element e, bool Function(Widget) test) {
  var found = false;
  e.visitAncestorElements((a) {
    if (test(a.widget)) {
      found = true;
      return false;
    }
    return true;
  });
  return found;
}

/// Controls keep their own type (buttons, chips); icons are glyphs, not text.
bool isControlOrHeading(Widget w) =>
    w is ButtonStyleButton ||
    w is ChoiceChip ||
    w is Icon ||
    w is DocumentHeading ||
    w is DocumentTitle ||
    // Figures, not running text: their labels are drawn to fit the boxes (O6, O6b).
    w is SpecOverviewChart ||
    w is HappyPathStrip;

const summary =
    'Speedometer shows how fast you go, in big digits you can read on a bike. '
    'It reads the phone GPS once a second and keeps the screen on while you ride.';

/// A Speedometer overview (the contract in M22's task 2), with a happy path.
Map<String, dynamic> speedometer({List<String> happyPath = const ['open', 'allow', 'ride', 'speed']}) => {
  'summary': summary,
  'happy_path': happyPath,
  'flow': {
    'nodes': [
      {'id': 'open', 'label': 'Open the app', 'kind': 'screen'},
      {'id': 'allow', 'label': 'Allow location', 'kind': 'action'},
      {'id': 'gps', 'label': 'Phone GPS', 'kind': 'outside'},
      {'id': 'ride', 'label': 'Ride', 'kind': 'action'},
      {'id': 'speed', 'label': 'Speed screen', 'kind': 'screen'},
      {'id': 'top', 'label': 'Highest speed', 'kind': 'data'},
      {'id': 'reset', 'label': 'Tap Reset', 'kind': 'action'},
    ],
    'edges': [
      {'from': 'open', 'to': 'allow', 'label': 'asks'},
      {'from': 'allow', 'to': 'gps'},
      {'from': 'allow', 'to': 'ride'},
      {'from': 'gps', 'to': 'speed', 'label': 'every second'},
      {'from': 'ride', 'to': 'speed'},
      {'from': 'speed', 'to': 'top', 'label': 'keeps'},
      {'from': 'reset', 'to': 'top', 'label': 'zeroes'},
    ],
  },
};

Future<void> next(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('next')));
  await tester.tap(find.byKey(const Key('next')));
  await tester.pumpAndSettle();
}

Future<void> back(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('back')));
  await tester.tap(find.byKey(const Key('back')));
  await tester.pumpAndSettle();
}

/// The font size of every non-heading text on the page, by its text.
Map<String, double?> bodySizes(WidgetTester tester, double body) {
  final sizes = <String, double?>{};
  for (final e in find.descendant(of: sheetsAndPane(), matching: find.byType(RichText)).evaluate()) {
    if (under(tester, e, isControlOrHeading)) continue;
    // M58 A1: the pane's header names the page (the ribbon's title, not running text).
    if (under(tester, e, (w) => w.key == const Key('approval-header'))) continue;
    final span = (e.widget as RichText).text;
    sizes[span.toPlainText()] = span.style?.fontSize;
    span.visitChildren((s) {
      expect(s.style?.fontSize ?? body, body, reason: 'a span of "${span.toPlainText()}"');
      return true;
    });
  }
  for (final e in find.descendant(of: sheetsAndPane(), matching: find.byType(EditableText)).evaluate()) {
    sizes['field: ${(e.widget as EditableText).controller.text}'] = (e.widget as EditableText).style.fontSize;
  }
  return sizes;
}

double topIn(WidgetTester tester, Key sheet, String text) =>
    tester.getRect(find.descendant(of: find.byKey(sheet), matching: find.text(text))).top;

double keyTopIn(WidgetTester tester, Key sheet, String key) =>
    tester.getRect(find.descendant(of: find.byKey(sheet), matching: find.byKey(Key(key)))).top;

void expectAscending(List<double> tops, String what) =>
    expect(tops, orderedEquals([...tops]..sort()), reason: what);

void main() {
  testWidgets('D1: every non-heading text and field on both pages renders at bodyLarge', (tester) async {
    await pumpAt(tester, 1920, fullSpec(), 2400);
    final body = themeOf(tester).textTheme.bodyLarge!.fontSize!;
    final sizes = bodySizes(tester, body);
    await next(tester);
    sizes.addAll(bodySizes(tester, body));
    // The lines this criterion names are among them.
    for (final t in [
      'Nothing is built until you approve the spec.',
      '• a list of tasks',
      'You may edit the spec before approving it.',
      'Who uses it?',
      'Criterion number 2 holds',
      'Kept from earlier runs',
      '2 adjusts left',
    ]) {
      expect(sizes.containsKey(t), isTrue, reason: '"$t" is on a page');
    }
    expect(sizes.keys.where((k) => k.contains('Then:')), isNotEmpty, reason: 'a "Then:" line');
    expect(sizes.keys.where((k) => k.startsWith('field: A small todo app.')), isNotEmpty);
    final wrong = {
      for (final MapEntry(:key, :value) in sizes.entries)
        if (value != body) key: value,
    };
    expect(wrong, isEmpty, reason: 'every line at $body');
  });

  testWidgets('D1: the error message is at body size too', (tester) async {
    final fake = await pumpAt(tester, 1920, fullSpec(), 2400);
    fake.answerError = Exception('nope');
    await next(tester);
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    final body = themeOf(tester).textTheme.bodyLarge!.fontSize!;
    final rich = tester.widget<RichText>(
      find.descendant(of: find.byKey(const Key('message')), matching: find.byType(RichText)),
    );
    expect(rich.text.style?.fontSize, body);
  });

  testWidgets('D2: one heading style, more space above than below; one bigger title per page', (
    tester,
  ) async {
    await pumpAt(tester, 1920, fullSpec(), 2400);
    final body = themeOf(tester).textTheme.bodyLarge!;
    final styles = <TextStyle?>{};

    void checkHeadings(List<String> names) {
      for (final h in names) {
        final heading = find.ancestor(of: find.text(h), matching: find.byType(DocumentHeading));
        expect(heading, findsOneWidget, reason: '"$h" is a DocumentHeading');
        final text = find.descendant(of: heading, matching: find.byType(RichText));
        // M58 A1: Build as and Builder are on the glass, in its light text: the same size and
        // weight, another colour.
        final style = tester.widget<RichText>(text).text.style;
        styles.add(TextStyle(fontSize: style?.fontSize, fontWeight: style?.fontWeight));
        final box = tester.getRect(heading);
        final r = tester.getRect(text);
        expect(r.top - box.top, greaterThan(box.bottom - r.bottom), reason: '"$h": more space above');
      }
    }

    double checkTitle(String title) {
      final found = find.byType(DocumentTitle);
      expect(found, findsOneWidget);
      expect(find.descendant(of: found, matching: find.text(title)), findsOneWidget);
      final firstSheet = find.byKey(leftKey).evaluate().isEmpty ? singleKey : leftKey;
      expect(find.descendant(of: find.byKey(firstSheet), matching: found), findsOneWidget);
      final top = tester.getRect(found).top;
      for (final e
          in find.descendant(of: find.byKey(firstSheet), matching: find.byType(RichText)).evaluate()) {
        expect(tester.getRect(find.byElementPredicate((x) => x == e)).top, greaterThanOrEqualTo(top));
      }
      return tester
          .widget<RichText>(find.descendant(of: found, matching: find.byType(RichText)))
          .text
          .style!
          .fontSize!;
    }

    checkHeadings(appHeadings);
    final title1 = checkTitle('Todo');
    await next(tester);
    checkHeadings(buildHeadings);
    final title2 = checkTitle('How it is built: Todo');
    expect(styles, hasLength(1), reason: 'one heading style on both pages');
    final h = styles.single!;
    expect(
      h.fontSize! > body.fontSize! || (h.fontSize == body.fontSize && h.fontWeight!.value >= 600),
      isTrue,
    );
    expect(title1, greaterThan(h.fontSize!));
    expect(title2, title1);
  });

  for (final (width, margin) in [(1920.0, 48.0), (600.0, 24.0)]) {
    testWidgets('D3: the white sheet lighter than the page, an edge, margins at $width', (tester) async {
      await pumpAt(tester, width);
      for (final page in [1, 2]) {
        if (page == 2) await next(tester);
        // M58 A1: the document lies in the window's white sheet, its margins inside it.
        final sheet = find.byKey(windowSheetKey);
        final rect = tester.getRect(sheet);
        final inner = DocumentStyle.sheetPadding(rect.width);
        expect(sheets(), findsWidgets);
        for (final t in find.descendant(of: sheets(), matching: find.byType(RichText)).evaluate()) {
          final r = tester.getRect(find.byElementPredicate((x) => x == t));
          if (r.height == 0) continue;
          expect(r.left, greaterThanOrEqualTo(rect.left + inner - 0.01));
          expect(r.right, lessThanOrEqualTo(rect.right - inner + 0.01));
        }
        expect(inner, margin, reason: 'the sheet\'s inner margin');
        // M44 W1: the sheet is milky glass (about 95 % white over the navy), with its light
        // edge; M48 W1: one shadow round the whole window.
        final colors = themeOf(tester).colorScheme;
        final milk = Color.alphaBlend(MilkyGlass.fill.last, DocumentPage.background(colors));
        expect(milk.computeLuminance(), greaterThan(DocumentPage.background(colors).computeLuminance()));
        expect(find.descendant(of: sheet, matching: find.byType(MilkyGlass)), findsOneWidget);
        expect(MilkyGlass.edgeWidth > 0 && MilkyGlass.shadow.blurRadius > 0, isTrue, reason: 'an edge and a shadow');
      }
    });
  }

  testWidgets(
    'D4: page 1 "The app" is one sheet without an overview, in order, ending with Next and Reject',
    (tester) async {
      await pumpAt(tester, 1920, fullSpec(), 2400);
      // O7: no overview, no right sheet and no empty heading.
      expect(find.byKey(singleKey), findsOneWidget);
      expect(find.byKey(rightKey), findsNothing);
      expect(find.text('How it works'), findsNothing);
      expect(find.text('The app at a glance'), findsNothing);
      final sheet = tester.getRect(find.byKey(singleKey));
      expect(sheet.width, lessThanOrEqualTo(760));
      // M58 A1: in the white sheet, right of the glass pane.
      expect(sheet.left, greaterThan(tester.getRect(find.byKey(paneKey)).right));
      final order = ['Todo', 'Nothing is built until you approve the spec.', ...appHeadings, 'Who uses it?'];
      expect(keyTopIn(tester, singleKey, 'spec-text'), greaterThan(topIn(tester, singleKey, 'Spec')));
      expect(keyTopIn(tester, singleKey, 'answer-0'), greaterThan(topIn(tester, singleKey, 'Questions')));
      expectAscending([for (final t in order) topIn(tester, singleKey, t)], 'page 1 order');
      // M58 A1: Next, then Reject, on the glass pane.
      final nextTop = keyTopIn(tester, paneKey, 'next');
      expect(keyTopIn(tester, paneKey, 'reject'), greaterThan(nextTop));
      expect(find.text('Next: how it is built'), findsOneWidget);
      // Page 2's content is not on page 1.
      for (final k in ['approve', 'back', 'layout-Stacked', 'builder-native']) {
        expect(find.byKey(Key(k)), findsNothing);
      }
    },
  );

  testWidgets('D4: page 2 "The build": Layouts to checks in the sheet, Build as to Back on the glass', (
    tester,
  ) async {
    await pumpAt(tester, 1920, fullSpec(), 2400);
    await next(tester);
    // M58 A1: one document column; what is decided is on the pane.
    expect(find.byKey(singleKey), findsOneWidget);
    expect(find.byKey(rightKey), findsNothing);
    final doc = tester.getRect(find.byKey(singleKey));
    expect(doc.width, lessThanOrEqualTo(760));
    expect(doc.width, greaterThanOrEqualTo(560));
    expect(doc.left, greaterThan(tester.getRect(find.byKey(paneKey)).right));
    expectAscending([
      topIn(tester, singleKey, 'How it is built: Todo'),
      for (final t in buildHeadings.take(3)) topIn(tester, singleKey, t),
    ], 'the sheet in order');
    expectAscending([
      for (final t in buildHeadings.skip(3)) topIn(tester, paneKey, t),
      keyTopIn(tester, paneKey, 'approve'),
      keyTopIn(tester, paneKey, 'reject'),
      keyTopIn(tester, paneKey, 'back'),
    ], 'the pane in order');
    // Page 1's content is not on page 2.
    for (final k in ['next', 'spec-text', 'answer-0']) {
      expect(find.byKey(Key(k)), findsNothing);
    }
  });

  for (final width in [1100.0, 600.0]) {
    testWidgets('D5: one sheet per page at $width, the same order, beside the pane', (tester) async {
      await pumpAt(tester, width, fullSpec(), 4000);
      for (final page in [1, 2]) {
        if (page == 2) await next(tester);
        expect(find.byKey(singleKey), findsOneWidget);
        expect(find.byKey(leftKey), findsNothing);
        expect(find.byKey(rightKey), findsNothing);
        final sheet = tester.getRect(find.byKey(singleKey));
        expect(sheet.width, lessThanOrEqualTo(760));
        expect(sheet.left, greaterThan(tester.getRect(find.byKey(paneKey)).right));
      }
      expectAscending([
        topIn(tester, singleKey, 'How it is built: Todo'),
        for (final t in buildHeadings.take(3)) topIn(tester, singleKey, t),
      ], 'page 2: the sheet in one column');
      expectAscending([
        for (final t in buildHeadings.skip(3)) topIn(tester, paneKey, t),
        keyTopIn(tester, paneKey, 'approve'),
        keyTopIn(tester, paneKey, 'back'),
      ], 'page 2: the pane');
    });
  }

  testWidgets('D6: the spec field reads as text: no border until focused, body font, a note', (tester) async {
    final fake = await pumpAt(tester, 1920, fullSpec(), 2400);
    final body = themeOf(tester).textTheme.bodyLarge!;
    final field = tester.widget<TextField>(find.byKey(const Key('spec-text')));
    final d = field.decoration!;
    expect(d.enabledBorder ?? d.border, InputBorder.none);
    expect(d.border, InputBorder.none);
    expect(d.focusedBorder, isNot(InputBorder.none));
    expect(d.helperText, isNull);
    final editable = tester.widget<EditableText>(
      find.descendant(of: find.byKey(const Key('spec-text')), matching: find.byType(EditableText)),
    );
    expect(editable.style.fontSize, body.fontSize);
    expect(editable.style.height, body.height);
    expect(editable.style.fontFamily, body.fontFamily);
    final note = find.text('You may edit the spec before approving it.');
    expect(note, findsOneWidget);
    final fieldRect = tester.getRect(find.byKey(const Key('spec-text')));
    final noteRect = tester.getRect(note);
    expect(noteRect.top, greaterThanOrEqualTo(fieldRect.bottom));
    expect(noteRect.top - fieldRect.bottom, lessThan(24));

    await tester.enterText(find.byKey(const Key('spec-text')), 'Edited.');
    await next(tester);
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer['edited_text'], 'Edited.');
  });

  testWidgets('D9: Next and Back keep every edit, send nothing, and Back shows page 1 at the top', (
    tester,
  ) async {
    final fake = await pumpAt(tester, 1920, fullSpec(text: 'A small todo app.\n\n' * 40));
    await tester.enterText(find.byKey(const Key('spec-text')), 'Edited spec.\n\n${'More.\n\n' * 40}');
    await tester.enterText(find.byKey(const Key('answer-0')), 'Just me');
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.byKey(const Key('next'))).onPressed, isNotNull);
    await next(tester); // scrolls page 1 down to reach Next
    expect(fake.answers, isEmpty, reason: 'Next sends nothing');
    expect(fake.rechecks, isEmpty);

    // Page 2 edits: a criterion and an override unchecked, another builder picked.
    // M37 S1: the page's header is 16 px taller than the ribbon was; the criterion may sit
    // just below the window.
    await tester.ensureVisible(find.byKey(const Key('criterion-c2')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('criterion-c2')));
    await tester.ensureVisible(find.byKey(const Key('override-demo-001')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('override-demo-001')));
    await tester.ensureVisible(find.byKey(const Key('builder-native')));
    await tester.tap(find.byKey(const Key('builder-native')));
    await tester.pumpAndSettle();

    await back(tester);
    expect(fake.answers, isEmpty, reason: 'Back sends nothing');
    final scroll = find.ancestor(of: find.byKey(singleKey), matching: find.byType(Scrollable)).first;
    expect(tester.state<ScrollableState>(scroll).position.pixels, 0, reason: 'page 1 at the top');
    // M29: the ribbon names the app too; the page's own title is the one that counts.
    expect(find.descendant(of: find.byKey(singleKey), matching: find.text('Todo')), findsOneWidget);
    expect(
      tester.widget<TextField>(find.byKey(const Key('spec-text'))).controller!.text,
      startsWith('Edited spec.'),
    );
    expect(tester.widget<TextField>(find.byKey(const Key('answer-0'))).controller!.text, 'Just me');

    await next(tester);
    expect(tester.widget<CheckboxListTile>(find.byKey(const Key('criterion-c2'))).value, isFalse);
    expect(tester.widget<CheckboxListTile>(find.byKey(const Key('criterion-c1'))).value, isTrue);
    expect(tester.widget<CheckboxListTile>(find.byKey(const Key('override-demo-001'))).value, isFalse);
    expect(tester.widget<ChoiceChip>(find.byKey(const Key('builder-native'))).selected, isTrue);
    expect(tester.widget<ChoiceChip>(find.byKey(const Key('target-web-small'))).selected, isTrue);
    await tester.ensureVisible(find.byKey(const Key('approve')));
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    final answer = fake.answers.single.answer;
    expect(answer['edited_text'], startsWith('Edited spec.'));
    expect(answer['answers'], {'Who uses it?': 'Just me'});
    expect(answer['criteria'], ['c1', 'c3']);
    expect(answer['overrides'], isEmpty);
    expect(answer['target'], 'web-small');
    expect(answer.containsKey('builder'), isFalse, reason: 'native is not named');
  });

  testWidgets('D9: an unanswered question does not block Next; the app bar arrow leaves from page 2', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1920, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fake = FakeEngineClient();
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => ApproveSpecScreen(client: fake, runId: 'r1', spec: fullSpec()),
                ),
              ),
              child: const Text('open'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    expect(find.text('Approve the spec'), findsOneWidget, reason: 'the window title as before');
    await next(tester);
    expect(find.byKey(const Key('approve')), findsOneWidget);
    expect(find.text('Approve the spec'), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    expect(find.byType(ApproveSpecScreen), findsNothing, reason: 'the arrow leaves the screen');
    expect(fake.answers, isEmpty);
  });

  testWidgets('D9: a failed Reject on page 1 shows its message on page 1', (tester) async {
    final fake = await pumpAt(tester, 1920, fullSpec(), 2400);
    fake.answerError = Exception('nope');
    await tester.tap(find.byKey(const Key('reject')));
    await tester.pumpAndSettle();
    expect(
      find.descendant(of: find.byKey(paneKey), matching: find.byKey(const Key('message'))),
      findsOneWidget,
    );
    expect(find.byType(ApproveSpecScreen), findsOneWidget);
  });

  for (final width in [600.0, 1100.0, 1920.0]) {
    testWidgets('D8: a long spec, 12 criteria and a long gap at $width, both pages, no exception', (
      tester,
    ) async {
      final long = List.filled(50, 'A paragraph of the spec that goes on for a while. ' * 2).join('\n\n');
      expect(long.length, greaterThanOrEqualTo(5000));
      await pumpAt(
        tester,
        width,
        fullSpec(text: long.substring(0, 5000), criteria: 12, gap: 'g' * 30 + ' gap words' * 27),
      );
      for (final page in [1, 2]) {
        expect(tester.takeException(), isNull);
        final scroll = find.byType(SingleChildScrollView).first;
        await tester.drag(scroll, const Offset(0, -20000));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        if (page == 1) await next(tester);
      }
      await tester.ensureVisible(find.byKey(const Key('approve')));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });
  }

  group('O7, O8: the overview on page 1', () {
    testWidgets('O7 at 1920: the happy path and TL;DR on the left, the big chart on the right', (
      tester,
    ) async {
      await pumpAt(tester, 1920, fullSpec(overview: speedometer()), 2400);
      expect(find.byKey(leftKey), findsOneWidget);
      expect(find.byKey(rightKey), findsOneWidget);
      final left = tester.getRect(find.byKey(leftKey));
      final right = tester.getRect(find.byKey(rightKey));
      expect(left.width, lessThanOrEqualTo(760));
      // M58 A1: beside the glass pane the sheet has less room: two columns of at least 560.
      expect(right.width, greaterThanOrEqualTo(560));
      expect(right.width, lessThanOrEqualTo(1000));
      expect(left.right, lessThan(right.left));
      expect(left.left, greaterThan(tester.getRect(find.byKey(paneKey)).right));
      expectAscending([
        topIn(tester, leftKey, 'Todo'),
        topIn(tester, leftKey, 'Nothing is built until you approve the spec.'),
        topIn(tester, leftKey, 'The app at a glance'),
        keyTopIn(tester, leftKey, 'happy-path'),
        topIn(tester, leftKey, 'TL;DR'),
        topIn(tester, leftKey, summary),
        topIn(tester, leftKey, overviewNote),
        for (final h in appHeadings) topIn(tester, leftKey, h),
      ], 'page 1 left sheet with an overview');
      expect(find.descendant(of: find.byKey(paneKey), matching: find.byKey(const Key('next'))), findsOneWidget);
      expectAscending([
        topIn(tester, rightKey, 'How it works'),
        topIn(tester, rightKey, overviewHowToRead),
        keyTopIn(tester, rightKey, 'overview-chart'),
      ], 'page 1 right sheet');
      // Same heading style as the others.
      TextStyle? styleOf(String h) => tester
          .widget<RichText>(
            find.descendant(
              of: find.ancestor(of: find.text(h), matching: find.byType(DocumentHeading)),
              matching: find.byType(RichText),
            ),
          )
          .text
          .style;
      for (final h in ['The app at a glance', 'TL;DR', 'How it works']) {
        expect(styleOf(h), styleOf('Spec'), reason: '"$h" is a heading like the others');
      }
      // The summary, the note and the reading line are body text (D1).
      final body = themeOf(tester).textTheme.bodyLarge!.fontSize!;
      final sizes = bodySizes(tester, body);
      for (final t in [summary, overviewNote, overviewHowToRead]) {
        expect(sizes[t], body, reason: '"$t" at body size');
      }
      expect(sizes.values.where((v) => v != body), isEmpty);
      // Harmless in two columns.
      await tester.tap(find.byKey(const Key('happy-path')));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });

    testWidgets('O7 at 1100: one sheet, the chart after the questions', (tester) async {
      await pumpAt(tester, 1100, fullSpec(overview: speedometer()), 4000);
      expect(find.byKey(singleKey), findsOneWidget);
      expect(find.byKey(rightKey), findsNothing);
      expectAscending([
        topIn(tester, singleKey, 'The app at a glance'),
        topIn(tester, singleKey, 'TL;DR'),
        topIn(tester, singleKey, 'Questions'),
        keyTopIn(tester, singleKey, 'answer-0'),
        topIn(tester, singleKey, 'How it works'),
        keyTopIn(tester, singleKey, 'overview-chart'),
      ], 'one column: the chart after the questions (M58 A1: Next on the glass pane)');
    });

    testWidgets('O7: in one column a tap on the happy path scrolls the big chart into view', (tester) async {
      await pumpAt(tester, 1100, fullSpec(overview: speedometer()), 900);
      final view = tester.getRect(find.byKey(windowSheetKey));
      expect(
        tester.getRect(find.byKey(const Key('overview-chart'))).top,
        greaterThan(view.bottom),
        reason: 'out of view at first',
      );
      await tester.tap(find.byKey(const Key('happy-path')));
      await tester.pumpAndSettle();
      final chart = tester.getRect(find.byKey(const Key('overview-chart')));
      expect(chart.top, greaterThanOrEqualTo(view.top));
      expect(chart.top, lessThan(view.bottom));
    });

    testWidgets('O8: the note says the chart is drawn from the spec as shaped, in the note colour (M44: outline read under 4.5:1)', (
      tester,
    ) async {
      await pumpAt(tester, 1920, fullSpec(overview: speedometer()), 2400);
      expect(overviewNote, 'Drawn from the spec as shaped: edits to the spec text are not in it.');
      final note = tester.widget<RichText>(
        find.descendant(of: find.text(overviewNote), matching: find.byType(RichText)).first,
      );
      expect(note.text.style!.color, themeOf(tester).colorScheme.onSurfaceVariant);
      // Editing the spec does not redraw the chart: the same summary, the same nodes.
      await tester.enterText(find.byKey(const Key('spec-text')), 'Something else entirely.');
      await tester.pumpAndSettle();
      expect(find.text(summary), findsOneWidget);
      expect(find.byKey(const Key('happy-node-speed')), findsOneWidget);
    });

    testWidgets('O7: an overview without a happy path shows TL;DR and the chart, no strip', (tester) async {
      await pumpAt(tester, 1920, fullSpec(overview: speedometer(happyPath: [])), 2400);
      expect(find.text('The app at a glance'), findsNothing);
      expect(find.byType(HappyPathStrip), findsNothing);
      expect(find.text('TL;DR'), findsOneWidget);
      expect(find.byType(SpecOverviewChart), findsOneWidget);
    });

    for (final width in [1920.0, 1100.0]) {
      testWidgets('O7: no overview at $width, none of it and one sheet', (tester) async {
        await pumpAt(tester, width, fullSpec(), 2400);
        for (final h in ['The app at a glance', 'TL;DR', 'How it works', overviewNote, overviewHowToRead]) {
          expect(find.text(h), findsNothing);
        }
        expect(find.byType(HappyPathStrip), findsNothing);
        expect(find.byType(SpecOverviewChart), findsNothing);
        expect(find.byKey(singleKey), findsOneWidget);
      });
    }

    for (final width in [600.0, 1100.0, 1920.0]) {
      testWidgets('D8 with an overview at $width: page 1 builds and scrolls', (tester) async {
        await pumpAt(tester, width, fullSpec(overview: speedometer(), criteria: 12));
        await tester.drag(find.byType(SingleChildScrollView).first, const Offset(0, -20000));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        await next(tester);
        expect(tester.takeException(), isNull);
      });
    }
  });
}
