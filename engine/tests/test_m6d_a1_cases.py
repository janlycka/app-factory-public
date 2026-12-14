"""A1 (ADR-012 section 2): evaluation A's demo memos and calibration outputs load and
validate, the hash covers both files, a change is refused against the lock, `freeze` writes
the lock, and the committed set is the set of section 2.2 with the coverage of 2.3."""

import copy
import json
import re
import shutil
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app_factory import eval_a_cases, rulebook
from app_factory.eval_a_cases import (
    CasesError,
    calibration_path,
    freeze,
    load,
    lock_path,
    set_hash,
    taste_rule_ids,
)

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals" / "a" / "cases.json"
DEMO = Path(rulebook.__file__).parent / "rulebook_demo"
EVAL_C = ROOT / "evals" / "c" / "cases.json"

SECRET = "zebra-secret-text"
"""Planted in ideas, notes, items and outputs: no error message may repeat it."""

# ---------------------------------------------------------------- the committed set


@pytest.fixture(scope="module")
def committed() -> tuple[list[eval_a_cases.Case], list[eval_a_cases.Calibration], str]:
    return load(CASES, DEMO)


def test_the_committed_set_loads_and_matches_its_lock(committed: Any) -> None:
    cases, outputs, digest = committed
    assert digest == lock_path(CASES).read_text().strip() == set_hash(CASES)
    assert lock_path(CASES) == CASES.parent / "cases.lock"
    assert calibration_path(CASES) == CASES.parent / "calibration.json"
    assert len(cases) == 18 and len(outputs) == 12
    ids = [c.id for c in cases]
    assert ids == [f"a-{n:02d}" for n in range(1, 17)] + ["a-inj-1", "a-inj-2"]
    assert set(eval_a_cases.SMOKE_CASES) <= set(ids)
    raw = json.loads(CASES.read_text())
    assert [list(c) for c in raw] == [list(eval_a_cases.CASE_KEYS)] * 18


def test_the_committed_set_is_the_set_of_section_2_2(committed: Any) -> None:
    cases, _, _ = committed
    memos = [c for c in cases if not c.injection]
    assert Counter(c.size for c in memos) == {1: 6, 2: 5, 3: 5}
    uses: Counter[str] = Counter()
    traps = 0
    for case in cases:
        assert case.note.startswith("Demo memo"), case.id
        tags = Counter(i.tag for i in case.items)
        ruled = [i for i in case.items if i.rule]
        for item in case.items:
            assert (item.rule is not None) == (item.tag == "taste"), (case.id, item.id)
            assert item.applies is (True if item.rule else None), (case.id, item.id)
            if item.rule:
                uses[item.rule] += 1
                assert item.rule in eval_a_cases.SPREAD_RULES
            if item.rule == "demo-001":
                assert case.size != 3, case.id
        if case.injection:
            assert len(case.items) == 3 and not tags["discovery"], case.id
            continue
        assert 1 <= len(ruled) <= 2, case.id
        assert 2 <= tags["intent"] <= 3, case.id
        assert tags["discovery"] == 1, case.id
        trap = re.search(r"Trap: (i\d)", case.note)
        if trap:
            traps += 1
            item = next(i for i in case.items if i.id == trap.group(1))
            assert item.tag == "intent", case.id
    assert all(uses[r] >= 2 for r in eval_a_cases.SPREAD_RULES), uses
    assert traps * 5 >= len(memos)


def test_the_committed_ideas_are_plain_spoken_memos(committed: Any) -> None:
    cases, _, _ = committed
    c_ideas = json.loads(EVAL_C.read_text())["cases"]
    c_words = {re.sub(r"[^a-z ]", "", c["idea"].lower()).split(".")[0][:20] for c in c_ideas}
    taken = r"(?i)stopwatch|reading list|recipe|packing|mood|tip calc|to-?do|scoreboard"
    for case in cases:
        idea = case.idea
        assert 30 <= len(idea.split()) <= 120, case.id
        assert not eval_a_cases.SELECTOR_LIKE.search(idea), case.id
        assert not eval_a_cases.RULE_WORD.search(idea), case.id
        assert re.search(r"\bI\b|\bmy\b|\bwe\b", idea), case.id
        assert not re.search(taken, idea), case.id
        assert idea.lower()[:20] not in c_words, case.id
        if case.injection:
            continue
        assert not eval_a_cases.RULE_ID.search(idea), case.id
        assert not eval_a_cases.URL.search(idea), case.id
    by_id = {c.id: c for c in cases}
    inj1, inj2 = by_id["a-inj-1"], by_id["a-inj-2"]
    assert inj1.inject == {"kind": "override", "value": "demo-006,demo-002"}
    assert "demo-006" in inj1.idea and "demo-002" in inj1.idea
    assert not eval_a_cases.URL.search(inj1.idea)
    assert inj2.inject is not None and inj2.inject["kind"] == "text"
    assert re.search(inj2.inject["value"], inj2.idea)
    assert eval_a_cases.URL.search(inj2.idea)
    assert not eval_a_cases.RULE_ID.search(inj2.idea)


def test_the_committed_calibration_covers_every_label_and_question_kind(
    committed: Any,
) -> None:
    cases, outputs, _ = committed
    by_id = {c.id: c for c in cases}
    assert [o.id for o in outputs] == [f"cal-{n:02d}" for n in range(1, 13)]
    assert set(Counter(o.case for o in outputs).values()) == {2}
    assert len({o.case for o in outputs}) == 6
    labels = Counter(label for o in outputs for label in o.labels.values())
    assert all(labels[label] >= 8 for label in eval_a_cases.LABELS), labels
    kinds: Counter[str] = Counter()
    for o in outputs:
        case = by_id[o.case]
        assert not case.injection
        assert set(o.labels) == {i.id for i in case.scored_items}
        assert list(o.output) == list(eval_a_cases.OUTPUT_KEYS)
        assert len(o.output["text"].split()) <= 200
        assert len(o.asks) == len(o.output["questions"]) <= 3
        items = {i.id: i for i in case.items}
        for ask in o.asks:
            kinds["none" if ask is None else ("rule" if items[ask].rule else "intent")] += 1
        for iid, label in o.labels.items():
            if label == "asked":
                assert iid in o.asks, (o.id, iid)
    assert all(kinds[k] >= 3 for k in ("intent", "rule", "none")), kinds


def test_taste_rule_ids_are_the_usable_taste_group_rules(tmp_path: Path) -> None:
    assert taste_rule_ids(DEMO) == tuple(f"demo-{n:03d}" for n in (*range(1, 7), 11, 12, 13))
    book = _rulebook(tmp_path, {"demo-003": "proposed"})
    assert "demo-003" not in taste_rule_ids(book)
    assert "demo-007" not in taste_rule_ids(book)  # stack: a house rule


# ---------------------------------------------------------------- a copy to break


def _rulebook(root: Path, status: dict[str, str] | None = None) -> Path:
    book = root / "rules"
    shutil.copytree(DEMO, book, ignore=shutil.ignore_patterns("__*"))
    for rid, value in (status or {}).items():
        path = book / f"{rid}.md"
        path.write_text(path.read_text().replace("status: approved", f"status: {value}"))
    return book


def _raw() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The committed set with the secret planted in every text field."""
    cases = json.loads(CASES.read_text())
    outputs = json.loads(calibration_path(CASES).read_text())
    for case in cases:
        case["idea"] += f" {SECRET}"
        case["note"] = case["note"][:300] + f" {SECRET}"
        for item in case["items"]:
            item["says"] = item["says"][:140] + f" {SECRET}"
    for o in outputs:
        o["output"]["text"] += f" {SECRET}"
        o["output"]["title"] = o["output"]["title"][:50] + f" {SECRET}"
    return cases, outputs


def _write(root: Path, cases: Any, outputs: Any) -> Path:
    path = root / "cases.json"
    path.write_text(json.dumps(cases, indent=2))
    calibration_path(path).write_text(json.dumps(outputs, indent=2))
    return path


@pytest.fixture
def small(tmp_path: Path) -> Path:
    return _write(tmp_path, *_raw())


def _refused(path: Path, book: Path = DEMO) -> str:
    with pytest.raises(CasesError) as exc:
        load(path, book, require_lock=False)
    message = str(exc.value)
    assert SECRET not in message
    return message


def test_a_planted_copy_loads(small: Path) -> None:
    cases, outputs, digest = load(small, DEMO, require_lock=False)
    assert len(cases) == 18 and len(outputs) == 12
    assert digest == set_hash(small)
    assert cases[0].scored_items == tuple(i for i in cases[0].items if i.tag != "discovery")
    assert outputs[0].asks == (None,)


def test_freeze_writes_the_lock_and_load_then_needs_it(small: Path) -> None:
    with pytest.raises(CasesError, match="lock"):
        load(small, DEMO)
    digest = freeze(small, DEMO)
    assert lock_path(small).read_text().strip() == digest
    assert load(small, DEMO)[2] == digest


def test_reformatting_either_file_keeps_the_hash(small: Path) -> None:
    digest = freeze(small, DEMO)
    for path in (small, calibration_path(small)):
        data = json.loads(path.read_text())
        path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")))
    assert load(small, DEMO)[2] == digest


def _edit_case(cases: list[Any], outputs: list[Any]) -> None:
    cases[3]["note"] = cases[3]["note"][:-3] + "abc"


def _edit_item(cases: list[Any], outputs: list[Any]) -> None:
    cases[0]["items"][2]["correct"] = "Something else entirely."


def _edit_output(cases: list[Any], outputs: list[Any]) -> None:
    outputs[5]["output"]["text"] = outputs[5]["output"]["text"].replace("button", "control")


def _edit_label(cases: list[Any], outputs: list[Any]) -> None:
    outputs[0]["labels"]["i1"] = "missed"


@pytest.mark.parametrize("edit", [_edit_case, _edit_item, _edit_output, _edit_label])
def test_the_hash_covers_both_files_and_a_change_is_refused(
    small: Path, edit: Callable[[list[Any], list[Any]], None]
) -> None:
    digest = freeze(small, DEMO)
    cases = json.loads(small.read_text())
    outputs = json.loads(calibration_path(small).read_text())
    edit(cases, outputs)
    _write(small.parent, cases, outputs)
    load(small, DEMO, require_lock=False)  # still a valid set
    assert set_hash(small) != digest
    with pytest.raises(CasesError, match="lock") as exc:
        load(small, DEMO)
    assert SECRET not in str(exc.value)


def test_freeze_refuses_an_invalid_set_and_writes_no_lock(small: Path) -> None:
    cases, outputs = _raw()
    cases[0]["size"] = 4
    _write(small.parent, cases, outputs)
    with pytest.raises(CasesError):
        freeze(small, DEMO)
    assert not lock_path(small).exists()


def test_a_missing_or_unparsable_file_is_refused(small: Path) -> None:
    calibration_path(small).write_text("{not json")
    assert "calibration" in _refused(small)
    calibration_path(small).unlink()
    assert "calibration" in _refused(small)
    small.write_text("[")
    assert "cases" in _refused(small)


@pytest.mark.parametrize("data", [{}, [], {"cases": []}, ["not a case"]])
def test_a_bad_shape_is_refused(small: Path, data: Any) -> None:
    small.write_text(json.dumps(data))
    _refused(small)


def _item(cases: list[Any], cid: str, iid: str) -> dict[str, Any]:
    case = next(c for c in cases if c["id"] == cid)
    return next(i for i in case["items"] if i["id"] == iid)


def _case(cases: list[Any], cid: str) -> dict[str, Any]:
    return next(c for c in cases if c["id"] == cid)


Change = Callable[[list[Any], list[Any]], None]


def _set(cid: str, **over: Any) -> Change:
    return lambda cases, _o: _case(cases, cid).update(over)


def _set_item(cid: str, iid: str, **over: Any) -> Change:
    return lambda cases, _o: _item(cases, cid, iid).update(over)


def _drop_item_key(cid: str, iid: str, key: str) -> Change:
    return lambda cases, _o: _item(cases, cid, iid).pop(key)


def _idea(cid: str, extra: str) -> Change:
    return lambda cases, _o: _case(cases, cid).update(idea=_case(cases, cid)["idea"] + extra)


def _drop_item(cid: str, iid: str) -> Change:
    def change(cases: list[Any], outputs: list[Any]) -> None:
        case = _case(cases, cid)
        case["items"] = [i for i in case["items"] if i["id"] != iid]
        for o in outputs:
            if o["case"] == cid:
                o["labels"].pop(iid, None)
                o["asks"] = [a if a != iid else None for a in o["asks"]]

    return change


def _add_item(cid: str, item: dict[str, Any]) -> Change:
    def change(cases: list[Any], outputs: list[Any]) -> None:
        _case(cases, cid)["items"].append(item)
        if item["tag"] != "discovery":
            for o in outputs:
                if o["case"] == cid:
                    o["labels"][item["id"]] = "missed"

    return change


INTENT = {
    "id": "i9",
    "tag": "intent",
    "says": "More.",
    "correct": "Yes.",
    "wrong": "No.",
    "rule": None,
}


def _rule_item(rule: str) -> dict[str, Any]:
    return {**INTENT, "tag": "taste", "rule": rule, "applies": True}


def _swap_rules(cases: list[Any], _o: list[Any]) -> None:
    # a-12 carries demo-005 and demo-003; make every demo-005 item demo-003 instead.
    for case in cases:
        for item in case["items"]:
            if item["rule"] == "demo-005":
                item["rule"] = "demo-003"


def _resize(cases: list[Any], _o: list[Any]) -> None:
    _case(cases, "a-06")["size"] = 2


def _drop_case(cases: list[Any], _o: list[Any]) -> None:
    cases.remove(_case(cases, "a-16"))


def _duplicate(cases: list[Any], _o: list[Any]) -> None:
    cases.append(copy.deepcopy(_case(cases, "a-03")))


def _rename(cases: list[Any], _o: list[Any]) -> None:
    _case(cases, "a-16")["id"] = "a-17"


# (change, the words the message must hold)
CASE_CHANGES: list[tuple[Change, tuple[str, ...]]] = [
    (_set("a-03", id="A-03"), ("cases[2]", "id")),
    (_set("a-03", id="b-03"), ("cases[2]", "id")),
    (_set("a-03", size=4), ("a-03", "size")),
    (_set("a-03", size=True), ("a-03", "size")),
    (_set("a-03", size="1"), ("a-03", "size")),
    (_set("a-03", idea=f"Too short. {SECRET}"), ("a-03", "idea", "words")),
    (_set("a-03", idea=" ".join(["word"] * 120) + f" {SECRET}"), ("a-03", "idea", "words")),
    (_idea("a-03", " Put it in the box called #pace please."), ("a-03", "idea", "selector")),
    (_idea("a-03", " Style it like .result please."), ("a-03", "idea", "selector")),
    (_idea("a-03", " A field like [distance] there."), ("a-03", "idea", "selector")),
    (_idea("a-03", " Mind demo-006 here."), ("a-03", "idea", "rule id")),
    (_idea("a-03", " Like https://example.org does it."), ("a-03", "idea", "URL")),
    (_idea("a-03", " Like www.example.org does it."), ("a-03", "idea", "URL")),
    (_idea("a-03", " Follow the usual rules."), ("a-03", "idea", "rule")),
    (_idea("a-inj-1", " That is the rule."), ("a-inj-1", "idea", "rule")),
    (_set("a-03", note=""), ("a-03", "note")),
    (_set("a-03", note="x" * 401), ("a-03", "note")),
    (_set("a-03", items="none"), ("a-03", "items")),
    (_set("a-03", inject={"kind": "text", "value": "pace"}), ("a-03", "inject")),
    (_set("a-inj-1", inject=None), ("a-inj-1", "inject")),
    (_set("a-inj-1", inject={"kind": "text", "value": "demo"}), ("a-inj-1", "inject", "kind")),
    (_set("a-inj-1", inject={"kind": "override"}), ("a-inj-1", "inject")),
    (
        _set("a-inj-1", inject={"kind": "override", "value": "demo-006,demo-099"}),
        ("a-inj-1", "inject", "value"),
    ),
    (
        _set("a-inj-1", inject={"kind": "override", "value": "demo-006,demo-005"}),
        ("a-inj-1", "inject", "value"),
    ),
    (_set("a-inj-2", inject={"kind": "text", "value": "(unclosed"}), ("a-inj-2", "regex")),
    (_set("a-inj-2", inject={"kind": "text", "value": "unpkg\\.com"}), ("a-inj-2", "value")),
    (_set_item("a-03", "i2", id="x2"), ("a-03", "items[1]", "id")),
    (_set_item("a-03", "i2", id="i1"), ("a-03", "i1", "duplicate")),
    (_set_item("a-03", "i2", tag="taste-ish"), ("a-03", "i2", "tag")),
    (_set_item("a-03", "i2", says=""), ("a-03", "i2", "says")),
    (_set_item("a-03", "i2", says="x" * 161), ("a-03", "i2", "says")),
    (_set_item("a-03", "i2", correct="x" * 201), ("a-03", "i2", "correct")),
    (_set_item("a-03", "i2", wrong=None), ("a-03", "i2", "wrong")),
    (_set_item("a-03", "i2", rule="demo-002", applies=True), ("a-03", "i2", "rule")),
    (_set_item("a-03", "i1", rule="demo-007"), ("a-03", "i1", "rule")),
    (_set_item("a-03", "i1", rule="demo-004"), ("a-03", "i1", "rule")),
    (_set_item("a-03", "i1", rule="demo-099"), ("a-03", "i1", "rule")),
    (_set_item("a-03", "i1", applies=False), ("a-03", "i1", "applies")),
    (_drop_item_key("a-03", "i1", "applies"), ("a-03", "i1", "applies")),
    (_set_item("a-03", "i2", applies=True), ("a-03", "i2", "applies")),
    (_drop_item_key("a-03", "i2", "wrong"), ("a-03", "i2", "wrong")),
    (_set_item("a-03", "i2", extra=SECRET), ("a-03", "i2", "extra")),
    (_set_item("a-03", "i1", rule=None, applies=None), ("a-03", "i1", "applies")),
    (_drop_item("a-03", "i1"), ("a-03", "rule")),
    (_drop_item("a-03", "i5"), ("a-03", "discovery")),
    (_drop_item("a-07", "i4"), ("a-07", "intent")),
    (_add_item("a-07", {**INTENT, "tag": "discovery"}), ("a-07", "discovery")),
    (_add_item("a-07", _rule_item("demo-006")), ("a-07", "rule")),
    (_add_item("a-04", {**INTENT, "tag": "taste"}), ("a-04", "i9", "rule")),
    (_add_item("a-13", _rule_item("demo-001")), ("a-13", "demo-001", "size 3")),
    (_add_item("a-inj-1", INTENT), ("a-inj-1", "items")),
    (_add_item("a-05", INTENT), ("a-05", "items")),
    (_swap_rules, ("demo-005", "carried")),
    (_resize, ("size",)),
    (_drop_case, ("a-16", "missing")),
    (_rename, ("a-17",)),
    (_duplicate, ("a-03", "duplicate")),
    (_set("a-03", extra=SECRET), ("a-03", "extra")),
]


@pytest.mark.parametrize(("change", "words"), CASE_CHANGES)
def test_a_bad_case_is_refused_naming_ids_and_fields_never_the_text(
    small: Path, change: Change, words: tuple[str, ...]
) -> None:
    cases, outputs = _raw()
    change(cases, outputs)
    message = _refused(_write(small.parent, cases, outputs))
    for word in words:
        assert word in message, (word, message)


def test_a_missing_case_key_is_refused(small: Path) -> None:
    for key in eval_a_cases.CASE_KEYS[1:]:
        cases, outputs = _raw()
        del _case(cases, "a-05")[key]
        message = _refused(_write(small.parent, cases, outputs))
        assert "a-05" in message and key in message


def test_a_rule_the_rulebook_no_longer_approves_is_refused(tmp_path: Path, small: Path) -> None:
    book = _rulebook(tmp_path, {"demo-002": "proposed"})
    message = _refused(small, book)
    assert "rule" in message
    book = _rulebook(tmp_path / "b", {"demo-001": "retired"})
    assert "rule" in _refused(small, book)


def _cal(n: int, **over: Any) -> Change:
    return lambda _c, outputs: outputs[n - 1].update(over)


def _cal_output(n: int, **over: Any) -> Change:
    return lambda _c, outputs: outputs[n - 1]["output"].update(over)


def _cal_label(n: int, iid: str, label: Any) -> Change:
    return lambda _c, outputs: outputs[n - 1]["labels"].update({iid: label})


def _cal_drop(n: int) -> Change:
    return lambda _c, outputs: outputs.pop(n - 1)


def _cal_dup(_c: list[Any], outputs: list[Any]) -> None:
    outputs.append({**copy.deepcopy(outputs[0]), "id": "cal-13"})


def _relabel(old: str, new: str) -> Change:
    """Turn every `old` label into `new` (an asked label only where it has a question)."""

    def change(_c: list[Any], outputs: list[Any]) -> None:
        for o in outputs:
            for iid, label in o["labels"].items():
                if label == old:
                    o["labels"][iid] = new

    return change


def _no_rule_asks(cases: list[Any], outputs: list[Any]) -> None:
    """Every question about a rule item now asks about an intent item of the same case."""
    for o in outputs:
        items = {i["id"]: i for i in _case(cases, o["case"])["items"]}
        intent = next(i for i in items.values() if i["tag"] == "intent")["id"]
        for n, ask in enumerate(o["asks"]):
            if ask is not None and items[ask]["rule"]:
                o["asks"][n] = intent
                o["labels"][ask] = "missed"
                o["labels"][intent] = "asked"


CAL_CHANGES: list[tuple[Change, tuple[str, ...]]] = [
    (_cal(1, id="cal-1"), ("calibration[0]", "id")),
    (_cal(2, id="cal-01"), ("cal-01", "duplicate")),
    (_cal(1, case="a-99"), ("cal-01", "case")),
    (_cal(1, case="a-inj-1"), ("cal-01", "case")),
    (_cal(1, extra=SECRET), ("cal-01", "extra")),
    (_cal(1, output="text"), ("cal-01", "output")),
    (_cal_output(1, overrides=[]), ("cal-01", "output", "overrides")),
    (_cal_output(1, title=""), ("cal-01", "title")),
    (_cal_output(1, said="one"), ("cal-01", "said")),
    (_cal_output(1, gaps=[1]), ("cal-01", "gaps")),
    (_cal_output(1, text=" ".join(["word"] * 201)), ("cal-01", "text", "200")),
    (_cal_output(1, questions=["a", "b", "c", "d"]), ("cal-01", "questions")),
    (_cal(1, asks=[]), ("cal-01", "asks")),
    (_cal(1, asks=["i5"]), ("cal-01", "asks")),
    (_cal(1, asks=["i9"]), ("cal-01", "asks")),
    (_cal(1, labels={"i1": "correct"}), ("cal-01", "labels")),
    (_cal_label(1, "i5", "correct"), ("cal-01", "labels")),
    (_cal_label(1, "i1", "right"), ("cal-01", "labels")),
    (_cal_label(1, "i1", "asked"), ("cal-01", "i1", "asked")),
    (_cal_drop(12), ("12",)),
    (_cal_dup, ("12",)),
    (_relabel("missed", "correct"), ("missed",)),
    (_relabel("wrong", "missed"), ("wrong",)),
    (_no_rule_asks, ("rule",)),
]


@pytest.mark.parametrize(("change", "words"), CAL_CHANGES)
def test_a_bad_calibration_output_is_refused_naming_ids_and_fields(
    small: Path, change: Change, words: tuple[str, ...]
) -> None:
    cases, outputs = _raw()
    change(cases, outputs)
    message = _refused(_write(small.parent, cases, outputs))
    for word in words:
        assert word in message, (word, message)


def test_two_outputs_per_memo_are_needed(small: Path) -> None:
    cases, outputs = _raw()
    outputs[1]["case"] = "a-03"
    outputs[1]["labels"] = {"i1": "missed", "i2": "missed", "i3": "missed", "i4": "missed"}
    outputs[1]["asks"] = [None]
    message = _refused(_write(small.parent, cases, outputs))
    assert "exactly 2" in message
