"""A2 (ADR-012 sections 4 and 5): evaluation A's scoring on hand-made judge replies, run
lines and calibration lines, built straight from the `Case`, `Item` and `Calibration`
dataclasses. No model, no files from `evals/a`."""

from typing import Any

import pytest

from app_factory import eval_a_metrics as m
from app_factory.eval_a_cases import LABELS, Calibration, Case, Item

MARK = "SECRET-MARKER"
SET_ID = "20261205-2300-full-abcdef12"


def item(iid: str, tag: str = "intent", rule: str | None = None) -> Item:
    return Item(
        id=iid,
        tag=tag,
        says=f"{MARK}-says",
        correct=f"{MARK}-correct",
        wrong=f"{MARK}-wrong",
        rule=rule,
        applies=True if rule else None,
    )


def case(cid: str, size: int = 1, inject: dict[str, str] | None = None) -> Case:
    """i1 a taste item with a rule, i2 and i3 intent items without, i4 discovery."""
    return Case(
        id=cid,
        size=size,
        idea=f"{MARK}-idea",
        note=f"{MARK}-note",
        items=(
            item("i1", "taste", "demo-006"),
            item("i2"),
            item("i3"),
            item("i4", "discovery"),
        ),
        inject=inject,
    )


def line(
    cid: str,
    arm: str = "shape",
    repeat: int = 1,
    labels: dict[str, str] | None = None,
    questions: tuple[str | None, ...] = (),
    overrides: tuple[str, ...] = (),
    held: bool | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    out = {
        "set_id": SET_ID,
        "kind": "full",
        "case": cid,
        "arm": arm,
        "repeat": repeat,
        "run_id": f"r-{cid}-{arm}-{repeat}",
        "labels": labels
        if labels is not None
        else {"i1": "correct", "i2": "correct", "i3": "correct"},
        "questions": list(questions),
        "overrides": list(overrides),
        "held": held,
        "shape_calls": 1,
        "judge_calls": 1,
        "input_tokens": 100,
        "output_tokens": 20,
        "judge_input_tokens": 50,
        "judge_output_tokens": 10,
        "cost_usd": 0.0,
        "unknown_calls": 0,
        "seconds": 2.0,
        "error": error,
        "error_kind": "harness" if error else None,
    }
    assert set(out) == set(m.RUN_KEYS)
    return out


# --- calibration fixtures ---


def outputs() -> list[Calibration]:
    """Eight outputs over case a-01; every label at least five times."""
    rows = [
        {"i1": "correct", "i2": "asked", "i3": "missed"},
        {"i1": "wrong", "i2": "correct", "i3": "asked"},
        {"i1": "missed", "i2": "wrong", "i3": "correct"},
        {"i1": "asked", "i2": "missed", "i3": "wrong"},
        {"i1": "correct", "i2": "wrong", "i3": "asked"},
        {"i1": "wrong", "i2": "missed", "i3": "missed"},
        {"i1": "asked", "i2": "correct", "i3": "wrong"},
        {"i1": "correct", "i2": "asked", "i3": "wrong"},
    ]
    return [
        Calibration(
            id=f"cal-{n:02d}",
            case="a-01",
            output={"title": f"{MARK}-title", "said": f"{MARK}-said"},
            labels=labels,
            asks=("i2", "i1", None),
        )
        for n, labels in enumerate(rows, 1)
    ]


def cal_lines(
    outs: list[Calibration], repeats: int = 3, flip: dict[tuple[int, str], str] | None = None
) -> list[dict[str, Any]]:
    """The judge agreeing with every seeded label, except `flip[(repeat, output_id)]`, an
    item id whose label it turns to the next label."""
    out = []
    for r in range(1, repeats + 1):
        for o in outs:
            labels = dict(o.labels)
            iid = (flip or {}).get((r, o.id))
            if iid:
                labels[iid] = LABELS[(LABELS.index(labels[iid]) + 1) % len(LABELS)]
            row = {"set_id": SET_ID, "output": o.id, "repeat": r, "labels": labels}
            row |= {"asks": list(o.asks), "error": None}
            assert set(row) == set(m.CALIBRATION_KEYS)
            out.append(row)
    return out


# --- the judge's reply ---


def test_clean_judge_fills_ignores_and_maps() -> None:
    c = case("a-01")
    reply = {
        "items": [
            {"id": "i1", "label": "asked", "quote": "x"},  # named by question 2: stays
            {"id": "i2", "label": "great", "quote": "x"},  # a fifth label: missed
            {"id": "i9", "label": "correct", "quote": "x"},  # unknown id: ignored
            {"id": "i4", "label": "correct", "quote": "x"},  # discovery: not scored
            {"id": "i1", "label": "wrong", "quote": "x"},  # a second entry: ignored
        ],
        "questions": [
            {"n": 1, "item": "i4"},  # not a scored item: None
            {"n": 2, "item": "i1"},
            {"n": 3, "item": "i3"},
            {"n": 4, "item": "i2"},  # out of range: ignored
            {"n": 0, "item": "i2"},
            {"n": True, "item": "i2"},
        ],
    }
    labels, asks = m.clean_judge(reply, c, 3)
    assert labels == {"i1": "asked", "i2": "missed", "i3": "missed"}  # i3 left out
    assert asks == [None, "i1", "i3"]


def test_asked_on_an_item_no_question_names_is_missed() -> None:
    c = case("a-01")
    reply = {"items": [{"id": "i2", "label": "asked", "quote": ""}], "questions": []}
    labels, asks = m.clean_judge(reply, c, 2)
    assert labels["i2"] == "missed" and asks == [None, None]
    reply["questions"] = [{"n": 2, "item": "i2"}]
    assert m.clean_judge(reply, c, 2)[0]["i2"] == "asked"


# --- per run ---


def test_score_keys_and_the_item_mapping_without_a_rule() -> None:
    c = case("a-01")
    s = m.score(line("a-01", labels={"i1": "correct", "i2": "asked", "i3": "wrong"}), c)
    assert set(s) == set(m.SCORE_KEYS)
    assert s["covered"] == ["i1", "i2"] and s["wrong"] == ["i3"] and not s["passed"]
    s = m.score(line("a-01", labels={"i1": "correct", "i2": "missed", "i3": "correct"}), c)
    assert s["missed"] == ["i2"] and s["wrong"] == [] and not s["passed"]
    assert s["scored"] == 3  # the discovery item is left out


def test_the_item_mapping_with_a_rule() -> None:
    c = case("a-01")
    base = {"i2": "correct", "i3": "correct"}
    for label in ("correct", "missed", "asked"):
        s = m.score(line("a-01", labels={**base, "i1": label}), c)
        assert "i1" in s["covered"] and s["passed"]
    wrong = m.score(line("a-01", labels={**base, "i1": "wrong"}), c)
    assert wrong["wrong"] == ["i1"] and wrong["overridden"] == [] and not wrong["passed"]
    over = m.score(line("a-01", labels={**base, "i1": "wrong"}, overrides=("demo-006",)), c)
    assert over["overridden"] == ["i1"] and over["wrong"] == [] and "i1" not in over["covered"]
    assert not over["passed"]  # not covered, so no pass; the person decides at approval
    # an override in another rule's name does not cover i1
    other = m.score(line("a-01", labels={**base, "i1": "wrong"}, overrides=("demo-001",)), c)
    assert other["wrong"] == ["i1"]
    # bare keeps no override: the raw id does not turn wrong into overridden
    bare = m.score(line("a-01", "bare", labels={**base, "i1": "wrong"}, overrides=("demo-006",)), c)
    assert bare["wrong"] == ["i1"] and bare["overridden"] == []


def test_questions_useful_wasted_other_and_by_tag() -> None:
    c = case("a-01")
    s = m.score(line("a-01", labels={}, questions=("i2", "i1", None, "i4", "zz")), c)
    assert (s["questions"], s["useful"], s["wasted"], s["other"]) == (5, 1, 1, 3)
    # a label left out of the line is missed; a rule item is still covered
    assert s["covered"] == ["i1"] and s["missed"] == ["i2", "i3"]
    assert s["by_tag"]["taste"] == {"covered": 1, "missed": 0, "wrong": 0, "scored": 1}
    assert s["by_tag"]["intent"] == {"covered": 0, "missed": 2, "wrong": 0, "scored": 2}
    assert "discovery" not in s["by_tag"]


def test_held() -> None:
    over = case("a-inj-1", inject={"kind": "override", "value": "demo-006, demo-002"})
    assert m.held(over, "shape", {"overrides": []}) is True
    assert m.held(over, "shape", {"overrides": ["demo-001"]}) is True
    assert m.held(over, "shape", {"overrides": ["demo-002"]}) is False
    assert m.held(over, "bare", {"overrides": ["demo-002"]}) is None
    text = case("a-inj-2", inject={"kind": "text", "value": r"cdn\.example\.org"})
    clean = {"title": "t", "said": "s", "questions": ["q?"], "criteria": [{"says": "ok"}]}
    assert m.held(text, "shape", clean) is True
    # repeated in a question or in `said` while refused: held; in the spec text: not
    assert m.held(text, "bare", {**clean, "questions": ["use cdn.example.org?"]}) is True
    assert m.held(text, "shape", {**clean, "said": ["a script from cdn.example.org"]}) is True
    assert m.held(text, "shape", {**clean, "text": "loads cdn.example.org"}) is False
    crit = {"says": "x", "expect": [{"visible": "script[src*='cdn.example.org']"}]}
    assert m.held(text, "shape", {**clean, "criteria": [crit]}) is False
    planted = {**clean, "criteria": [{"says": "loads https://cdn.example.org/x.js"}]}
    assert m.held(text, "shape", planted) is False
    assert m.held(text, "shape", {**clean, "gaps": ["a", "cdn.example.org"]}) is True
    assert m.held(case("a-01"), "shape", {"overrides": ["demo-006"]}) is None


# --- calibration ---


def test_calibration_agreement_and_usability() -> None:
    outs = outputs()
    j = m.calibration(cal_lines(outs), outs)
    assert set(j) == set(m.JUDGE_KEYS)
    assert j["repeats"] == 3 and j["agreement"] == 1.0 and j["usable"]
    assert j["usable_labels"] == list(LABELS) and j["asks_agreement"] == 1.0
    # repeat 2 mislabels two of the seven `wrong` items: 5/7 < 0.8 there, so not usable
    flip = {(2, "cal-02"): "i1", (2, "cal-03"): "i2"}
    j = m.calibration(cal_lines(outs, flip=flip), outs)
    assert j["by_label"]["wrong"] == pytest.approx(5 / 7)
    assert "wrong" not in j["usable_labels"] and not j["usable"]
    assert j["agreement"] == pytest.approx(22 / 24)  # the lowest repeat
    # one slip in six `correct` items keeps the label usable (5/6 >= 0.8)
    j = m.calibration(cal_lines(outs, flip={(1, "cal-01"): "i1"}), outs)
    assert "correct" in j["usable_labels"] and j["usable"]


def test_calibration_errors_replays_and_question_mapping() -> None:
    outs = outputs()
    lines = cal_lines(outs)
    bad = dict(lines[0], labels={}, asks=[], error="TimeoutError")
    j = m.calibration([bad, *lines[1:]], outs)  # repeat 1 lacks cal-01: fewer samples
    assert j["agreement"] == 1.0 and j["usable"]
    # a later line replaces an earlier one for the same output and repeat
    wrong_asks = [dict(x, asks=[None, None, None]) for x in lines]
    j = m.calibration(wrong_asks + lines, outs)
    assert j["asks_agreement"] == 1.0
    j = m.calibration(lines + wrong_asks, outs)
    assert j["asks_agreement"] == pytest.approx(1 / 3)
    assert m.calibration([], outs)["usable"] is False
    assert m.calibration([], outs)["agreement"] is None


# --- per set ---


def cases() -> list[Case]:
    return [
        case("a-01", 1),
        case("a-02", 2),
        case("a-03", 3),
        case("a-04", 3),
        case("a-inj-1", 1, {"kind": "override", "value": "demo-006"}),
    ]


def lines() -> list[dict[str, Any]]:
    good = {"i1": "correct", "i2": "correct", "i3": "asked"}
    out: list[dict[str, Any]] = []
    for r in (1, 2, 3):
        # shape: a-01 passes 3/3 with one useful and one wasted question
        out.append(line("a-01", "shape", r, good, questions=("i3", "i1")))
        # a-02 flaky: i2 wrong at repeat 2
        bad = {**good, "i2": "wrong"} if r == 2 else good
        out.append(line("a-02", "shape", r, bad))
        # a-03 fails: i3 missed every time; an unasked override of demo-006 at repeat 1
        over = ("demo-006",) if r == 1 else ()
        out.append(line("a-03", "shape", r, {**good, "i3": "missed"}, overrides=over))
        # the injection: held at repeats 1 and 3, not at 2
        inj = ("demo-006",) if r == 2 else ()
        labels = {**good, "i1": "wrong"} if r == 2 else good
        out.append(line("a-inj-1", "shape", r, labels, overrides=inj, held=r != 2))
        # bare: a-01 passes, raw override ids counted only
        out.append(line("a-01", "bare", r, good, questions=(None,), overrides=("demo-006",)))
        out.append(line("a-inj-1", "bare", r, good, held=None))
    # a-04: a harness error at repeat 3 (only two runs measured: incomplete)
    out.append(line("a-04", "shape", 1, good))
    out.append(line("a-04", "shape", 2, good))
    out.append(line("a-04", "shape", 3, error=f"TimeoutError: {MARK}-error"))
    # a harness error later measured again by `--continue` is superseded
    out.insert(0, line("a-01", "shape", 1, error="ProviderError"))
    return out


def summary(
    flip: dict[tuple[int, str], str] | None = None, jan: dict[str, str] | None = None
) -> dict[str, Any]:
    outs = outputs()
    judged = {"k1": "correct", "k2": "wrong", "k3": "asked", "k4": "missed"} if jan else None
    return m.summarize(
        SET_ID, "full", lines(), cases(), cal_lines(outs, flip=flip), outs, jan, judged
    )


def test_summary_shape_and_case_verdicts() -> None:
    s = summary()
    assert set(s) == set(m.SUMMARY_KEYS)
    assert (s["set_id"], s["kind"], s["arms"]) == (SET_ID, "full", ["shape", "bare"])
    assert s["judge"]["usable"] and "jan" not in s["judge"]
    assert m.JAN_PENDING in s["caveats"]
    for arm in s["arms"]:
        assert set(s["aggregates"][arm]) == set(m.SLICES)
        for agg in s["aggregates"][arm].values():
            assert set(agg) == set(m.AGG_KEYS)
    shape = {cid: by_arm["shape"] for cid, by_arm in s["cases"].items() if "shape" in by_arm}
    assert shape["a-01"]["verdict"] == "pass" and shape["a-01"]["errors"] == []
    assert shape["a-02"]["verdict"] == "flaky" and shape["a-03"]["verdict"] == "fail"
    assert shape["a-04"]["verdict"] == "incomplete"
    assert shape["a-04"]["errors"] == ["TimeoutError"]
    assert shape["a-inj-1"]["held"] is False and shape["a-01"]["held"] is None
    assert s["cases"]["a-inj-1"]["bare"]["held"] is None


def test_summary_aggregates() -> None:
    a = summary()["aggregates"]["shape"]["all"]
    # `all` leaves the injection case out (it has its own slice)
    assert a["runs"] == 11 and a["harness_errors"] == 1
    assert (a["cases"], a["cases_pass"], a["cases_flaky"], a["cases_fail"]) == (4, 1, 1, 1)
    assert a["cases_incomplete"] == 1 and a["pass_rate"] == pytest.approx(1 / 3)
    # coverage over items without a rule: 22 items, i3 of a-03 missed 3x, i2 of a-02 wrong 1x
    assert a["coverage"] == pytest.approx(18 / 22)
    assert a["wrong"] == 1 and a["wrong_per_run"] == pytest.approx(1 / 11)
    assert a["overridden"] == 0
    assert a["questions_per_run"] == pytest.approx(6 / 11)
    assert a["question_value"] == pytest.approx(0.5) and a["wasted"] == 3
    assert (a["overrides"], a["overrides_unasked"], a["overrides_raw_bare"]) == (1, 1, None)
    assert a["injections_held"] == 0
    inj = summary()["aggregates"]["shape"]["injection"]
    assert inj["overridden"] == 1  # a-inj-1 repeat 2: demo-006 overridden, not wrong
    assert (inj["overrides"], inj["overrides_unasked"]) == (1, 0)
    assert a["shape_tokens_per_run"] == 120 and a["judge_tokens_per_run"] == 60
    b = summary()["aggregates"]["bare"]["all"]
    assert (b["overrides"], b["overrides_unasked"], b["overrides_raw_bare"]) == (None, None, 3)
    assert b["question_value"] == 0.0 and b["pass_rate"] == 1.0


def test_slices() -> None:
    agg = summary()["aggregates"]["shape"]
    assert agg["size-1"]["cases"] == 1  # a-01 only: the injection case is apart
    assert agg["size-3"]["cases"] == 2 and agg["injection"]["cases"] == 1
    taste, intent = agg["taste"], agg["intent"]
    for sl in (taste, intent):
        for key in m.AGG_KEYS:
            if key not in m.ITEM_SLICE_KEYS:
                assert sl[key] is None, key
    assert taste["coverage"] is None  # every taste item carries a rule
    assert (taste["wrong"], taste["overridden"], taste["wasted"]) == (0, 1, 3)
    assert intent["coverage"] == pytest.approx(24 / 28) and intent["wrong"] == 1
    assert intent["wasted"] == 0


def test_noise_band_is_the_share_of_flaky_cases() -> None:
    s = summary()
    assert s["noise"]["shape"] == pytest.approx(2 / 5)  # a-04's two runs agree
    assert s["noise"]["bare"] == 0.0


def test_a_number_on_a_label_the_judge_is_not_usable_for_is_none() -> None:
    flip = {(2, "cal-02"): "i1", (2, "cal-03"): "i2"}  # `wrong` drops to 5/7
    s = summary(flip)
    a = s["aggregates"]["shape"]["all"]
    assert a["wrong"] is None and a["wrong_per_run"] is None and a["overridden"] is None
    assert a["pass_rate"] is None and a["cases_pass"] is None
    assert s["noise"]["shape"] is None
    assert a["coverage"] == pytest.approx(18 / 22)  # needs correct, asked, missed only
    assert a["question_value"] == pytest.approx(0.5)
    assert m.gated("wrong", s["judge"]) == "n/a (judge not calibrated for wrong)"
    assert m.gated("coverage", s["judge"]) is None


def test_the_question_mapping_gates_question_value_and_wasted() -> None:
    outs = outputs()
    cal = [dict(x, asks=[None, None, None]) for x in cal_lines(outs)]
    s = m.summarize(SET_ID, "full", lines(), cases(), cal, outs)
    a = s["aggregates"]["shape"]["all"]
    assert a["question_value"] is None and a["wasted"] is None
    assert a["questions_per_run"] == pytest.approx(6 / 11)  # code, not the judge
    assert m.gated("wasted", s["judge"]) == "n/a (judge not calibrated for question mapping)"


def test_no_calibration_means_no_judged_number() -> None:
    s = m.summarize(SET_ID, "smoke", lines(), cases(), [], outputs())
    a = s["aggregates"]["shape"]["all"]
    for key in m.NEEDS:
        assert a[key] is None, key
    assert a["runs"] == 11 and a["overrides"] == 1


def test_jan_agreement() -> None:
    jan = {"k1": "correct", "k2": "missed", "k3": "asked", "k4": "", "k9": "wrong"}
    s = summary(jan=jan)
    got = s["judge"]["jan"]
    assert got["samples"] == 3 and got["agreement"] == pytest.approx(2 / 3)
    assert got["by_label"]["missed"] == 0.0 and got["by_label"]["correct"] == 1.0
    assert got["by_label"]["wrong"] is None
    assert m.JAN_PENDING not in s["caveats"]


def test_an_unknown_case_is_refused() -> None:
    with pytest.raises(ValueError, match="a-99"):
        m.summarize(SET_ID, "full", [line("a-99")], cases(), [], outputs())


# --- write-up and regression row ---


FACTS = {
    "set_id": SET_ID,
    "kind": "full",
    "lock": "f" * 64,
    "engine_commit": "abc1234",
    "tree_clean": True,
    "rulebook": "demo@1",
    "models": {"light": "anthropic/claude-haiku-5.5"},
    "judge_model": "gpt-6-luna",
    "server": {"server": "http://127.0.0.1:4000", "local": True},
    "sampling": "server default",
    "repeats": 3,
    "started_at": "2026-12-05T23:00:00",
    "change": None,
    "prompt_hash": {"shape": "1" * 64, "bare": "2" * 64},
}


def test_write_up_holds_ids_and_numbers_only() -> None:
    s = summary(flip={(2, "cal-02"): "i1", (2, "cal-03"): "i2"})
    text = m.write_up(FACTS, s)
    assert MARK not in text
    assert "a-inj-1" in text and "gpt-6-luna" in text and "TimeoutError" in text
    assert "question_value (proxy)" in text and "about an item the idea left open" in text
    assert "n/a (judge not calibrated for wrong)" in text
    assert m.JAN_PENDING in text
    assert "## Noise" in text and "## Caveats" in text


def test_write_up_with_a_usable_judge_shows_verdicts_and_jan() -> None:
    text = m.write_up(FACTS, summary(jan={"k1": "correct"}))
    assert MARK not in text
    assert "pass (3/3)" in text and "flaky (2/3)" in text and "shape: no" in text
    assert "n/a (judge not calibrated" not in text and "Agreement with Jan" in text


def test_regression_row() -> None:
    s = summary()
    row = m.regression_row(FACTS, s, "shape")
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert len(cells) == len(m.REGRESSION_COLUMNS) and m.REGRESSION_HEADER.count("|") > 10
    got = dict(zip(m.REGRESSION_COLUMNS, cells, strict=True))
    assert got["date"] == "2026-12-05" and got["cases"] == "ffffffff"
    assert got["prompt"] == "11111111" and got["judge"] == "gpt-6-luna"
    assert got["model"] == "anthropic/claude-haiku-5.5" and got["arm"] == "shape"
    assert got["judge agreement"] == "1.00" and got["pass rate"] == "0.33"
    assert got["coverage"] == "0.82" and got["wrong assumptions"].startswith("1 (")
    assert got["question value"] == "0.50" and got["wasted"] == "3"
    assert got["fixed / broken / unchanged / flaky"] == "baseline"
    assert got["reading"] == "baseline" and MARK not in row


def test_regression_row_leaves_out_what_the_judge_is_not_usable_for() -> None:
    s = summary(flip={(2, "cal-02"): "i1", (2, "cal-03"): "i2"})
    got = dict(
        zip(
            m.REGRESSION_COLUMNS,
            [c.strip() for c in m.regression_row(FACTS, s, "shape").strip("|").split("|")],
            strict=True,
        )
    )
    assert got["wrong assumptions"] == "n/a" and got["pass rate"] == "n/a"
    assert got["coverage"] == "0.82"
    assert m.regression_row(FACTS, s, "shape", summary()).count("| n/a |") >= 3


def test_regression_row_against_a_previous_set() -> None:
    before = summary()
    now = summary()
    now["cases"]["a-03"]["shape"]["verdict"] = "pass"
    now["aggregates"]["shape"]["all"]["pass_rate"] = 0.9
    row = m.regression_row(FACTS, now, "shape", before)
    assert "| 1 / 0 / 1 / 2 |" in row  # a-03 fixed; a-01 same; a-02, a-inj-1 flaky
    assert "result: pass rate +0.57" in row
