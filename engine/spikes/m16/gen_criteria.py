#!/usr/bin/env python3
"""Spike F (M16): ADR-019 section 6.2's generator, written by hand before task 1.

Reads one case (id) from a cases JSON file (ADR-019 section 17.3's shape) and prints
test/factory_criteria_test.dart. Pure and deterministic. Not engine code.

    python3 -I gen_criteria.py CASES.json CASE_ID > factory_criteria_test.dart
"""

import json
import re
import sys
import unicodedata

HEADER = """\
// Written by App Factory from the approved criteria.
// App Factory restores this file if it changes.
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:factory_app/main.dart';

Future<void> openApp(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.625;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(const FactoryApp());
  await tester.pumpAndSettle();
}

Finder keyed(String key) => find.byKey(ValueKey<String>(key));

Finder keyedPrefix(String prefix) => find.byWidgetPredicate((w) =>
    w.key is ValueKey<String> &&
    (w.key! as ValueKey<String>).value.startsWith(prefix));

Finder hasText(String key, String part) => find.descendant(
    of: keyed(key), matching: find.textContaining(part), matchRoot: true);

Future<void> fillKey(WidgetTester tester, String key, String value) async {
  final field = find.descendant(
      of: keyed(key), matching: find.byType(EditableText), matchRoot: true);
  await tester.enterText(field.first, value);
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  await tester.ensureVisible(keyed(key));
  await tester.tap(keyed(key));
  await tester.pumpAndSettle();
}

void main() {
"""

KEY = re.compile(r"^[a-z][a-z0-9-]{0,39}$")


def key(k):
    if not KEY.match(k):
        raise ValueError(f"bad key {k!r}")
    return f"'{k}'"


def dart_string(s):
    units = []
    for ch in s:
        b = ch.encode("utf-16-le")
        units += [int.from_bytes(b[i:i + 2], "little") for i in range(0, len(b), 2)]
    return f"String.fromCharCodes(const [{', '.join(map(str, units))}])"


def comment(s):
    return "".join(
        " " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in s
    )


def step_line(st):
    if "fill" in st:
        return f"await fillKey(tester, {key(st['fill'])}, {dart_string(st['value'])});"
    if "click" in st:
        return f"await tapKey(tester, {key(st['click'])});"
    raise ValueError(f"bad step {st!r}")


def expect_line(ex):
    if "visible" in ex:
        return f"expect(keyed({key(ex['visible'])}), findsOneWidget);"
    if "absent" in ex:
        return f"expect(keyed({key(ex['absent'])}), findsNothing);"
    if "text" in ex:
        return f"expect(hasText({key(ex['text'])}, {dart_string(ex['contains'])}), findsWidgets);"
    if "count" in ex:
        n = int(ex["equals"])
        assert 0 <= n <= 100 and ex["count"].endswith("-")
        return f"expect(keyedPrefix({key(ex['count'])}),findsNWidgets({n}));"
    raise ValueError(f"bad expectation {ex!r}")


def generate(criteria):
    out = [HEADER]
    for i, c in enumerate(criteria, 1):
        cid = f"c{i:02d}"
        out.append(f"  // {cid}: {comment(c['says'])}\n")
        out.append(f"  testWidgets('{cid}', (tester) async {{\n")
        out.append("    await openApp(tester);\n")
        for st in c.get("steps", []):
            out.append(f"    {step_line(st)}\n")
        for ex in c["expect"]:
            out.append(f"    {expect_line(ex)}\n")
        out.append("  });\n")
    out.append("}\n")
    return "".join(out)


def main(path, case_id):
    cases = json.load(open(path, encoding="utf-8"))["cases"]
    case = next(c for c in cases if c["id"] == case_id)
    sys.stdout.write(generate(case["criteria"]))


if __name__ == "__main__":
    main(*sys.argv[1:3])
