// D5: the spec approval screen shows the spec (said, implied, gaps, text) and up to three
// questions with answer fields; Approve and Reject send the engine's answer shape; a
// 409/422 is shown as a plain message and the screen stays.
// D13: proposed overrides are listed with checkboxes (checked by default) and Approve
// always sends `overrides` with the checked ids.
// D16 (ADR-009): "How the build is checked" lists the spec's criteria with checkboxes
// (checked by default), steps and expectations as plain text, the dropped ones in grey
// with their reason; Approve always sends `criteria` with the kept ids.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

final spec = SpecPending.fromJson(const {
  'kind': 'spec',
  'spec': {
    'title': 'Todo',
    'said': ['a list of tasks'],
    'implied': ['tasks are saved'],
    'gaps': ['who uses it'],
    'text': 'A small todo app.',
  },
  'questions': ['Who uses it?', 'Phone or desktop?', 'Dark mode?', 'A fourth one'],
});

final overriding = SpecPending.fromJson(const {
  'kind': 'spec',
  'spec': {
    'title': 'Lorem page',
    'said': ['no heading'],
    'implied': [],
    'gaps': [],
    'text': 'One page of lorem ipsum, no heading.',
    'overrides': [
      {'rule_id': 'demo-001', 'principle': 'Every page has a heading', 'why': 'The idea asks for **no heading** <b>at all</b>'},
      {'rule_id': 'demo-004', 'principle': 'No placeholder text', 'why': 'The idea asks for lorem ipsum'},
    ],
  },
  'questions': [],
});

final checked = SpecPending.fromJson(const {
  'kind': 'spec',
  'spec': {
    'title': 'Shopping list',
    'text': 'A one-page list.',
    'overrides': [],
    'criteria': [
      {
        'id': 'c01',
        'says': 'Adding an item shows it in the list',
        'steps': [
          {'fill': '#new', 'value': 'milk'},
          {'press': '#new', 'key': 'Enter'},
        ],
        'expect': [
          {'text': 'ul li', 'contains': 'milk'},
          {'count': 'ul li', 'equals': 1},
        ],
      },
      {
        'id': 'c02',
        'says': 'Items survive a reload',
        'steps': [
          {'fill': '#new', 'value': 'eggs'},
          {'click': 'button.add'},
          {'reload': true},
        ],
        'expect': [
          {'visible': 'ul li'},
          {'absent': '.error'},
        ],
      },
    ],
    'criteria_dropped': [
      {'says': 'The button works', 'reason': 'expect.0.visible: value_error'},
    ],
    'criteria_fixed': false,
  },
  'questions': [],
});

Future<FakeEngineClient> pumpSpec(WidgetTester tester, [SpecPending? which]) async {
  tester.view.physicalSize = const Size(1200, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  await tester.pumpWidget(MaterialApp(
    home: Builder(
      builder: (context) => Scaffold(
        body: TextButton(
          onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => ApproveSpecScreen(client: fake, runId: 'r1', spec: which ?? spec))),
          child: const Text('open'),
        ),
      ),
    ),
  ));
  await tester.tap(find.text('open'));
  await tester.pumpAndSettle();
  return fake;
}

void main() {
  testWidgets('shows said, implied, gaps, the text and at most three questions', (tester) async {
    await pumpSpec(tester);
    expect(find.text('• a list of tasks'), findsOneWidget);
    expect(find.text('• tasks are saved'), findsOneWidget);
    expect(find.text('• who uses it'), findsOneWidget);
    expect(find.text('A small todo app.'), findsOneWidget);
    expect(find.text('Who uses it?'), findsOneWidget);
    expect(find.text('Dark mode?'), findsOneWidget);
    expect(find.text('A fourth one'), findsNothing);
    expect(find.byKey(const Key('answer-2')), findsOneWidget);
    expect(find.byKey(const Key('answer-3')), findsNothing);
  });

  testWidgets('Approve sends decision, answers and the edited text', (tester) async {
    final fake = await pumpSpec(tester);
    await tester.enterText(find.byKey(const Key('answer-0')), 'Just me');
    await tester.enterText(find.byKey(const Key('spec-text')), 'A small todo app for one person.');
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();

    final call = fake.answers.single;
    expect(call.runId, 'r1');
    expect(call.kind, 'spec');
    expect(call.answer, {
      'decision': 'approve',
      'answers': {'Who uses it?': 'Just me'},
      'edited_text': 'A small todo app for one person.',
      'overrides': <String>[],
      'criteria': <String>[],
    });
    expect(find.byType(ApproveSpecScreen), findsNothing, reason: 'closes after success');
  });

  testWidgets('Approve without edits sends edited_text null', (tester) async {
    final fake = await pumpSpec(tester);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer, {
      'decision': 'approve',
      'answers': {},
      'edited_text': null,
      'overrides': <String>[],
      'criteria': <String>[],
    });
  });

  testWidgets('Reject sends reject', (tester) async {
    final fake = await pumpSpec(tester);
    await tester.tap(find.byKey(const Key('reject')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer, {'decision': 'reject'});
  });

  for (final (status, error, fields, words) in [
    (409, 'run not waiting', <String>[], 'not waiting for this answer'),
    (422, 'invalid answer', ['decision'], 'did not accept the answer (decision)'),
  ]) {
    testWidgets('a $status is a plain message and the screen stays', (tester) async {
      final fake = await pumpSpec(tester);
      fake.answerError = EngineRefused(status, error, fields);
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('approve')));
      await tester.pumpAndSettle();
      expect(find.byType(ApproveSpecScreen), findsOneWidget);
      final message = tester.widget<Text>(find.byKey(const Key('message'))).data!;
      expect(message, contains(words));
      expect(message, isNot(contains('$status')));
    });
  }

  testWidgets('D13: no proposed override shows no override section', (tester) async {
    await pumpSpec(tester);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('This spec overrides these rules'), findsNothing);
    expect(find.byType(CheckboxListTile), findsNothing);
  });

  testWidgets('D13: proposed overrides are listed, checked by default, why as plain text',
      (tester) async {
    await pumpSpec(tester, overriding);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('This spec overrides these rules'), findsOneWidget);
    expect(find.text('demo-001: Every page has a heading'), findsOneWidget);
    expect(find.text('demo-004: No placeholder text'), findsOneWidget);
    expect(find.text('The idea asks for **no heading** <b>at all</b>'), findsOneWidget,
        reason: 'shown as typed, never as markdown or HTML');
    for (final id in ['demo-001', 'demo-004']) {
      expect(tester.widget<CheckboxListTile>(find.byKey(Key('override-$id'))).value, isTrue);
    }
  });

  testWidgets('D13: Approve with all checked sends every proposed id', (tester) async {
    final fake = await pumpSpec(tester, overriding);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer['overrides'], ['demo-001', 'demo-004']);
  });

  testWidgets('D13: an unchecked override is left out', (tester) async {
    final fake = await pumpSpec(tester, overriding);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('override-demo-001')));
    await tester.pumpAndSettle();
    expect(tester.widget<CheckboxListTile>(find.byKey(const Key('override-demo-001'))).value,
        isFalse);
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer['overrides'], ['demo-004']);
  });

  testWidgets('D13: all unchecked still sends overrides, as an empty list', (tester) async {
    final fake = await pumpSpec(tester, overriding);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('override-demo-001')));
    await tester.tap(find.byKey(const Key('override-demo-004')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    final answer = fake.answers.single.answer;
    expect(answer.containsKey('overrides'), isTrue);
    expect(answer['overrides'], isEmpty);
  });

  testWidgets('D13: Reject with proposed overrides sends reject', (tester) async {
    final fake = await pumpSpec(tester, overriding);
    await tester.tap(find.byKey(const Key('reject')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer, {'decision': 'reject'});
  });

  testWidgets('D16: no criteria (an older engine) shows no criteria section and sends []',
      (tester) async {
    expect(spec.criteria, isEmpty);
    expect(spec.criteriaDropped, isEmpty);
    final fake = await pumpSpec(tester);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('How the build is checked'), findsNothing);
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    final answer = fake.answers.single.answer;
    expect(answer.containsKey('criteria'), isTrue);
    expect(answer['criteria'], isEmpty);
  });

  testWidgets('D16: each criterion is a row, checked by default, steps and expectations as text',
      (tester) async {
    await pumpSpec(tester, checked);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('How the build is checked'), findsOneWidget);
    expect(find.text('Adding an item shows it in the list'), findsOneWidget);
    expect(find.text('Items survive a reload'), findsOneWidget);
    for (final id in ['c01', 'c02']) {
      expect(tester.widget<CheckboxListTile>(find.byKey(Key('criterion-$id'))).value, isTrue);
    }
    final rows = tester
        .widgetList<CheckboxListTile>(find.byType(CheckboxListTile))
        .map((t) => (t.subtitle! as Text).data!)
        .toList();
    expect(rows[0], contains('fill #new with "milk"'));
    expect(rows[0], contains('press Enter in #new'));
    expect(rows[0], contains('ul li contains "milk"'));
    expect(rows[0], contains('ul li: exactly 1'));
    expect(rows[1], contains('click button.add'));
    expect(rows[1], contains('reload the page'));
    expect(rows[1], contains('ul li is visible'));
    expect(rows[1], contains('.error is absent'));
    // Steps come before expectations.
    expect(rows[0].indexOf('press Enter'), lessThan(rows[0].indexOf('ul li contains')));
  });

  testWidgets('D16: dropped criteria are listed in grey with their reason', (tester) async {
    await pumpSpec(tester, checked);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    final dropped = find.byKey(const Key('criterion-dropped-0'));
    expect(dropped, findsOneWidget);
    final text = tester.widget<Text>(dropped);
    expect(text.data, contains('The button works'));
    expect(text.data, contains('expect.0.visible: value_error'));
    expect(text.style?.color, isNotNull);
    expect(find.byType(CheckboxListTile), findsNWidgets(2), reason: 'a dropped one has no box');
  });

  testWidgets('D16: only dropped criteria still show the section', (tester) async {
    final onlyDropped = SpecPending.fromJson(const {
      'kind': 'spec',
      'spec': {
        'text': 't',
        'criteria_dropped': [
          {'says': 'The button works', 'reason': 'no steps'},
        ],
      },
    });
    await pumpSpec(tester, onlyDropped);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('How the build is checked'), findsOneWidget);
    expect(find.byKey(const Key('criterion-dropped-0')), findsOneWidget);
  });

  testWidgets('D16: Approve with all checked sends every proposed id', (tester) async {
    final fake = await pumpSpec(tester, checked);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer['criteria'], ['c01', 'c02']);
  });

  testWidgets('D16: an unticked criterion is left out', (tester) async {
    final fake = await pumpSpec(tester, checked);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('criterion-c01')));
    await tester.pumpAndSettle();
    expect(tester.widget<CheckboxListTile>(find.byKey(const Key('criterion-c01'))).value, isFalse);
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer['criteria'], ['c02']);
  });

  testWidgets('D16: every box unticked still sends criteria, as an empty list', (tester) async {
    final fake = await pumpSpec(tester, checked);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('criterion-c01')));
    await tester.tap(find.byKey(const Key('criterion-c02')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    final answer = fake.answers.single.answer;
    expect(answer.containsKey('criteria'), isTrue);
    expect(answer['criteria'], isEmpty);
  });

  testWidgets('D16: Reject with criteria sends reject only', (tester) async {
    final fake = await pumpSpec(tester, checked);
    await tester.tap(find.byKey(const Key('reject')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer, {'decision': 'reject'});
  });

  test('D16: step and expectation words, unknown shapes do not crash', () {
    expect(stepWords(const {'fill': '#new', 'value': 'milk'}), 'fill #new with "milk"');
    expect(stepWords(const {'press': '#new', 'key': 'Enter'}), 'press Enter in #new');
    expect(stepWords(const {'click': 'button.add'}), 'click button.add');
    expect(stepWords(const {'reload': true}), 'reload the page');
    expect(expectWords(const {'visible': '#x'}), '#x is visible');
    expect(expectWords(const {'absent': '#x'}), '#x is absent');
    expect(expectWords(const {'text': 'ul li', 'contains': 'milk'}), 'ul li contains "milk"');
    expect(expectWords(const {'count': 'ul li', 'equals': 1}), 'ul li: exactly 1');
    expect(stepWords(const {'hover': '#a'}), 'hover #a');
    expect(expectWords(const {}), '');
    final odd = SpecPending.fromJson(const {
      'spec': {
        'criteria': [
          {'id': 'c09', 'says': 'x', 'steps': 'not a list', 'expect': [3, 'y'], 'extra': 1},
        ],
        'criteria_dropped': [
          {'says': 'z'},
        ],
      },
    });
    expect(odd.criteria.single.id, 'c09');
    expect(odd.criteria.single.steps, isEmpty);
    expect(odd.criteriaDropped.single.reason, '');
  });
}
