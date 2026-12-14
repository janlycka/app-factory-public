// M9 (ADR-015 section 3): the plan stage tells when similar earlier builds were found
// by keyword only, and why, in plain words.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';

EngineEvent _event([Map<String, dynamic> data = const {}]) => EngineEvent(
      seq: 1,
      runId: 'r-1',
      at: DateTime.utc(2026, 12, 6),
      type: 'precedents_keyword_only',
      stage: 'plan',
      data: data,
    );

void main() {
  const prefix = 'Similar earlier builds found by keyword only';

  test('no-embeddings', () {
    expect(eventLine(_event({'reason': 'no-embeddings'})),
        '$prefix (this server has no embeddings)');
  });

  test('deadline', () {
    expect(eventLine(_event({'reason': 'deadline'})),
        '$prefix (the embedding call took too long)');
  });

  for (final reason in ['host', 'transport', 'http', 'reply']) {
    test(reason, () {
      expect(eventLine(_event({'reason': reason})), '$prefix (the embedding call failed)');
    });
  }

  test('an unknown reason is shown as it is', () {
    expect(eventLine(_event({'reason': 'quota-gone'})), '$prefix (quota-gone)');
  });

  test('a missing payload gives the line without a reason', () {
    expect(eventLine(_event()), prefix);
    expect(eventLine(_event({'reason': null})), prefix);
    expect(eventLine(_event({'reason': '  '})), prefix);
  });
}
