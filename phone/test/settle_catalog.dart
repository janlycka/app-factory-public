// Waiting for the catalog's real I/O in widget tests (M21, fix of a
// flaky first-start test).
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:flutter_test/flutter_test.dart';

/// Lets the catalog's real I/O (sqlite on temp files) run until nothing is
/// loading or busy, then settles.
///
/// Real I/O only moves inside [WidgetTester.runAsync], and each of its steps
/// needs a turn of its own; how many turns a pull takes depends on how busy
/// the machine is. So the wait is by the real clock, not by a count of
/// turns: a count that was enough on a quiet machine ran out inside the full
/// `just check`, and pumpAndSettle then spun on the still-running progress
/// bar until it timed out. Past [limit] this fails and says why.
///
/// With [until], also waits until that holds (for example, until a load
/// that has not started yet has finished).
Future<void> settleCatalog(
  WidgetTester tester,
  Catalog catalog, {
  bool Function()? until,
  Duration limit = const Duration(seconds: 30),
}) async {
  final clock = Stopwatch()..start();
  for (var i = 0; ; i++) {
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 10)),
    );
    await tester.pump(const Duration(milliseconds: 1));
    final idle = !catalog.busy && !catalog.loading;
    if (i >= 3 && idle && (until?.call() ?? true)) break;
    if (clock.elapsed > limit) {
      fail(
        'After ${limit.inSeconds} s the catalog is still '
        '${idle ? 'not where the test waits for it' : 'loading or busy'}.',
      );
    }
  }
  await tester.pumpAndSettle();
}
