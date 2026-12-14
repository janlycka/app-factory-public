"""W2: the generator (ADR-019 section 6.2). `flutter_target.generate(criteria)` gives the
header byte for byte, then one `testWidgets('<id>', ...)` per criterion in order with
section 3's line per part, then `}`; twice gives identical bytes; hostile values appear
only inside `String.fromCharCodes(const [...])` whose code units decode back to them; a
`says` with line breaks or control characters stays on its one `//` line; `count` writes
`findsNWidgets(n)`."""

import re
from typing import Any

import pytest

from app_factory import criteria, flutter_target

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
"""ADR-019 section 6.2's header, copied here by hand: the test pins it."""

PHONE = "flutter-android"
CODES = re.compile(r"String\.fromCharCodes\(const \[([0-9, ]*)\]\)")


def _crits(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return criteria.validate_fixed(raw, target=PHONE)


def _decode(units: str) -> str:
    nums = [int(x) for x in units.split(",") if x.strip()]
    return b"".join(n.to_bytes(2, "little") for n in nums).decode("utf-16-le")


GYM = [
    {"says": "The log opens empty", "expect": [{"visible": "add-set"}, {"absent": "set-row-0"}]},
    {
        "says": "Two sets are listed",
        "steps": [{"fill": "exercise", "value": "Squat"}, {"click": "add-set"}],
        "expect": [
            {"count": "set-row-", "equals": 2},
            {"text": "set-row-0", "contains": "Squat"},
        ],
    },
]


def test_header_then_one_test_per_criterion_then_the_end() -> None:
    text = flutter_target.generate(_crits(GYM))
    assert flutter_target.HEADER == HEADER
    assert text.startswith(HEADER)
    body = text[len(HEADER) :]
    sq = "String.fromCharCodes(const [83, 113, 117, 97, 116])"
    assert body == (
        "  // c01: The log opens empty\n"
        "  testWidgets('c01', (tester) async {\n"
        "    await openApp(tester);\n"
        "    expect(keyed('add-set'), findsOneWidget);\n"
        "    expect(keyed('set-row-0'), findsNothing);\n"
        "  });\n"
        "\n"
        "  // c02: Two sets are listed\n"
        "  testWidgets('c02', (tester) async {\n"
        "    await openApp(tester);\n"
        f"    await fillKey(tester, 'exercise', {sq});\n"
        "    await tapKey(tester, 'add-set');\n"
        "    expect(keyedPrefix('set-row-'), findsNWidgets(2));\n"
        f"    expect(hasText('set-row-0', {sq}), findsWidgets);\n"
        "  });\n"
        "}\n"
    )


def test_the_same_criteria_give_the_same_bytes() -> None:
    a = flutter_target.generate(_crits(GYM))
    b = flutter_target.generate([dict(c) for c in _crits(GYM)])
    assert a.encode() == b.encode()


LS, PS, ZWSP = chr(0x2028), chr(0x2029), chr(0x200B)
"""Line separator, paragraph separator, zero-width space."""

HOSTILE = [
    "'",
    '"',
    "\\",
    "$",
    "${x}",
    "\r",
    "\n",
    LS,
    "\u0085",
    "');} void x() {",
    "😀 é",
]


@pytest.mark.parametrize("value", HOSTILE)
def test_hostile_values_live_only_in_char_code_lists(value: str) -> None:
    crits = _crits(
        [
            {
                "says": "hostile",
                "steps": [{"fill": "name", "value": value}],
                "expect": [{"text": "out", "contains": value}],
            }
        ]
    )
    text = flutter_target.generate(crits)
    found = CODES.findall(text)
    assert [_decode(u) for u in found] == [value, value]
    rest = CODES.sub("CODES", text)
    body = rest[len(HEADER) :]
    if value.strip() and value not in ("'",):
        assert value not in body
    # the body's only quotes are around keys and the id
    assert body.count("'") == 2 * 3  # 'c01', 'name', 'out'
    assert "\r" not in text and LS not in text and "\u0085" not in text
    assert len(body.splitlines()) == 7


@pytest.mark.parametrize("bad", ["\r", "\n", LS, PS, "\u0085", "\t", "\x00", ZWSP])
def test_says_stays_on_its_one_comment_line(bad: str) -> None:
    says = f"one{bad}void evil() {{}}{bad}two"
    crits = [{"id": "c01", "says": says, "steps": [], "expect": [{"visible": "a"}]}]
    text = flutter_target.generate(crits)
    body = text[len(HEADER) :]
    first = body.splitlines()[0]
    assert first.startswith("  // c01: one")
    assert "void evil() {}" in first and first.endswith("two")
    assert bad not in first
    assert body.count("\n") == 6 and len(body.splitlines()) == 6


def test_count_writes_the_integer() -> None:
    crits = _crits([{"says": "s", "expect": [{"count": "row-", "equals": 17}]}])
    assert "    expect(keyedPrefix('row-'), findsNWidgets(17));\n" in flutter_target.generate(crits)


def test_a_key_outside_the_pattern_is_refused() -> None:
    """A tampered record cannot put Dart into a key literal."""
    bad = [{"id": "c01", "says": "s", "steps": [], "expect": [{"visible": "a');x('"}]}]
    with pytest.raises(ValueError):
        flutter_target.generate(bad)
    with pytest.raises(ValueError):
        flutter_target.generate([{**bad[0], "id": "c1'", "expect": [{"visible": "a"}]}])
