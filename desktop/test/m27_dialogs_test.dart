// M27 S3 (docs/milestones/M27.criteria.md, ADR-028 section 1): every dialog is a
// DocumentDialog: document margins, the title in the document's title style, body text at
// the body size, actions at the bottom right, as tall as its content and scrolling only
// when taller than the window.
import 'dart:io';

import 'package:app_factory_desktop/ui/document_dialog.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/rule_dialogs.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const window = Size(1920, 1200);

/// A button that opens [open]'s dialog, in a 1920×1200 window.
Future<void> openDialog(WidgetTester tester, Future<void> Function(BuildContext) open) async {
  tester.view.physicalSize = window;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: Builder(
        builder: (context) => TextButton(onPressed: () => open(context), child: const Text('open')),
      ),
    ),
  ));
  await tester.tap(find.text('open'));
  await tester.pumpAndSettle();
}

Rect sheet(WidgetTester tester) =>
    tester.getRect(find.descendant(of: find.byType(DocumentDialog), matching: find.byType(Material)).first);

void main() {
  group('S3 each dialog is a DocumentDialog', () {
    testWidgets('the reason dialog (reject, retire)', (tester) async {
      await openDialog(tester, (c) => showDialog<String>(
          context: c,
          builder: (_) => const ReasonDialog(title: 'Retire this rule', confirmLabel: 'Retire', keyPrefix: 'retire')));
      expect(find.byType(DocumentDialog), findsOneWidget);
      expect(find.byType(AlertDialog), findsNothing);
      // The title in the document's dialog title style, the actions at the bottom right.
      final context = tester.element(find.byType(DocumentDialog));
      final title = tester.widget<Text>(find.byKey(const Key('document-dialog-title')));
      expect(title.style, DocumentStyle.of(context).dialogTitle);
      final box = sheet(tester);
      final confirm = tester.getRect(find.byKey(const Key('retire-confirm')));
      expect(box.right - confirm.right, closeTo(DocumentStyle.dialogPadding, 1));
      expect(box.bottom - confirm.bottom, closeTo(DocumentStyle.dialogPadding, 1));
      expect(tester.getRect(find.byKey(const Key('retire-reason'))).left - box.left,
          closeTo(DocumentStyle.dialogPadding, 1));
    });

    testWidgets('the edit rule dialog', (tester) async {
      await openDialog(tester, (c) => showDialog<RuleEdit>(
          context: c, builder: (_) => EditRuleDialog(rule: makeRule('learned-001'))));
      expect(find.byType(DocumentDialog), findsOneWidget);
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.byKey(const Key('edit-confirm')), findsOneWidget);
    });

    testWidgets('a short rule\'s dialog is shorter than half the window', (tester) async {
      final fake = FakeEngineClient()
        ..ruleList = [makeRule('demo-001', principle: 'A page says what it is for.', status: 'approved')];
      await openDialog(tester, (c) => showRuleDialog(c, fake, 'demo-001'));
      expect(find.byType(DocumentDialog), findsOneWidget);
      expect(find.text('A page says what it is for.'), findsOneWidget);
      expect(find.byKey(const Key('retire')), findsOneWidget);
      expect(sheet(tester).height, lessThan(window.height / 2));
      final scroll = tester.state<ScrollableState>(find.descendant(
          of: find.byKey(DocumentDialog.scrollKey), matching: find.byType(Scrollable)));
      expect(scroll.position.maxScrollExtent, 0, reason: 'no scrolling for a short rule');
    });

    testWidgets('a long rule\'s dialog fits the window and scrolls', (tester) async {
      final fake = FakeEngineClient()
        ..ruleList = [
          makeRule('demo-002', status: 'approved', history: [
            for (var i = 0; i < 80; i++)
              {'at': '2026-12-04T10:00:00Z', 'status': 'approved', 'decision': 'edit', 'by': 'api', 'reason': 'change $i'},
          ]),
        ];
      await openDialog(tester, (c) => showRuleDialog(c, fake, 'demo-002'));
      expect(tester.takeException(), isNull);
      expect(sheet(tester).height, lessThanOrEqualTo(window.height));
      final scroll = tester.state<ScrollableState>(find.descendant(
          of: find.byKey(DocumentDialog.scrollKey), matching: find.byType(Scrollable)));
      expect(scroll.position.maxScrollExtent, greaterThan(0));
    });
  });

  test('S3 no AlertDialog or bare Dialog is left in the app', () {
    final left = <String>[];
    for (final file in Directory('lib').listSync(recursive: true).whereType<File>()) {
      if (!file.path.endsWith('.dart')) continue;
      final lines = file.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        if (RegExp(r'\b(AlertDialog|SimpleDialog|Dialog)\(').hasMatch(lines[i]) &&
            !file.path.endsWith('document_dialog.dart')) {
          left.add('${file.path}:${i + 1}');
        }
      }
    }
    expect(left, isEmpty);
  });
}
