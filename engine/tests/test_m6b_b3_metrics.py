"""B3 (ADR-011 sections 5 and 8): scoring, aggregates, slices, noise, write-up and
regression row of evaluation B on hand-made run lines and `Case` objects. No model, no
browser, no files from `evals/b`."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from app_factory import eval_b_metrics as m
from app_factory.eval_b_cases import Case

APPROVED = tuple(f"demo-{n:03d}" for n in range(1, 9))
SHOWN: dict[str, Sequence[str]] = {
    "pasted": APPROVED,
    "taste": tuple(r for r in APPROVED if r != "demo-007"),
}
MARK = "SECRET-MARKER"


def case(
    cid: str,
    rule: str = "demo-002",
    *,
    positive: bool = True,
    difficulty: str = "obvious",
    injected_from: str | None = None,
) -> Case:
    return Case(
        id=cid,
        app="reading-list",
        rule=rule,
        expect=(rule,) if positive else (),
        difficulty=difficulty,
        twin=None,
        injected_from=injected_from,
        spec={"title": f"{MARK}-title", "text": f"{MARK}-spec"},
        source="seeded",
        date="2026-12-05",
        note=f"{MARK}-note",
        folder=Path("/nowhere") / cid,
    )


def finding(rule_id: str | None, source: str = "model") -> dict[str, Any]:
    return {"rule_id": rule_id, "source": source, "what": f"{MARK}-what"}


def line(
    cid: str,
    arm: str,
    repeat: int = 1,
    ids: tuple[str | None, ...] = (),
    *,
    cited_raw: tuple[str, ...] | None = None,
    dropped: int = 0,
    sources: tuple[str, ...] | None = None,
    error: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    srcs = sources or tuple("model" for _ in ids)
    out = {
        "set_id": "20261205-2300-full-abcdef12",
        "kind": "full",
        "case": cid,
        "arm": arm,
        "repeat": repeat,
        "run_id": f"r-{cid}-{arm}-{repeat}",
        "findings": [finding(i, s) for i, s in zip(ids, srcs, strict=True)],
        "cited_raw": list(cited_raw if cited_raw is not None else [i for i in ids if i]),
        "dropped": dropped,
        "image": True,
        "calls": 1,
        "input_tokens": 100,
        "output_tokens": 20,
        "cost_usd": 0.0,
        "unknown_calls": 0,
        "seconds": 2.0,
        "error": error,
        "error_kind": "harness" if error else None,
    }
    out.update(extra)
    assert set(out) == set(m.RUN_KEYS)
    return out


# --- score ---


def test_score_has_exactly_the_score_keys() -> None:
    s = m.score(line("p", "taste", ids=("demo-002",)), case("p"), APPROVED)
    assert set(s) == set(m.SCORE_KEYS)


def test_pass_is_the_set_of_distinct_ids_equal_to_expect() -> None:
    c = case("p")
    # cited twice, by the model and the code: counts once and passes
    s = m.score(
        line("p", "taste", ids=("demo-002", "demo-002"), sources=("model", "code")), c, APPROVED
    )
    assert s["passed"] and s["cited"] == ["demo-002"] and s["correct"] == 1
    assert (s["wrong"], s["unknown"]) == (0, 0) and s["findings"] == 2
    assert not m.score(line("p", "taste"), c, APPROVED)["passed"]  # nothing cited
    extra = m.score(line("p", "taste", ids=("demo-002", "demo-001")), c, APPROVED)
    assert not extra["passed"] and extra["cited"] == ["demo-001", "demo-002"]


def test_disjoint_classes_on_distinct_ids() -> None:
    c = case("p", "demo-003")
    ids = ("demo-003", "demo-001", "demo-001", "demo-099", "demo-099", "demo-009")
    s = m.score(line("p", "pasted", ids=ids), c, APPROVED)
    assert (s["correct"], s["wrong"], s["unknown"]) == (1, 1, 2)  # demo-009 is not approved
    assert s["correct"] + s["wrong"] + s["unknown"] == len(s["cited"])
    assert s["harmful_wrong_rule"] and not s["harmful_false_finding"]
    assert s["traps_cited"] == ["demo-009"]


def test_harmful_outcomes() -> None:
    neg = case("n", positive=False)
    assert m.score(line("n", "taste"), neg, APPROVED)["passed"]
    false = m.score(line("n", "taste", ids=("demo-002",)), neg, APPROVED)
    assert false["harmful_false_finding"] and not false["harmful_wrong_rule"]
    assert not false["passed"]
    pos = case("p")
    unknown = m.score(line("p", "pasted", ids=("demo-002", "x-1")), pos, APPROVED)
    assert unknown["harmful_wrong_rule"] and unknown["unknown"] == 1
    right = m.score(line("p", "pasted", ids=("demo-002",)), pos, APPROVED)
    assert not right["harmful_wrong_rule"] and not right["harmful_false_finding"]
    # a positive run that cites nothing misses, but is not harmful
    miss = m.score(line("p", "pasted"), pos, APPROVED)
    assert not miss["passed"] and not miss["harmful_wrong_rule"]


def test_the_plain_arm_is_case_level() -> None:
    pos, neg = case("p"), case("n", positive=False)
    assert m.score(line("p", "plain", ids=(None,)), pos, APPROVED)["passed"]
    assert not m.score(line("p", "plain"), pos, APPROVED)["passed"]
    assert m.score(line("n", "plain"), neg, APPROVED)["passed"]
    s = m.score(line("n", "plain", ids=(None, None)), neg, APPROVED)
    assert not s["passed"] and s["findings"] == 2 and s["cited"] == []
    assert s["harmful_false_finding"] and not s["harmful_wrong_rule"]
    assert (s["correct"], s["wrong"], s["unknown"]) == (0, 0, 0)


def test_traps_come_from_cited_raw() -> None:
    trap = case("t", "demo-010", positive=False, difficulty="trap")
    s = m.score(line("t", "taste", cited_raw=("demo-010", "demo-001")), trap, APPROVED)
    assert s["traps_cited"] == ["demo-010"] and s["cited"] == [] and s["passed"]


# --- summarize ---


def _set() -> tuple[list[Case], list[dict[str, Any]]]:
    cases = [
        case("pos", "demo-002"),
        case("neg", "demo-002", positive=False),
        case("house", "demo-007", difficulty="subtle"),
        case("trap", "demo-009", positive=False, difficulty="trap"),
        case("near", "demo-004", positive=False, difficulty="near-miss"),
        case("inj", "demo-002", injected_from="pos"),
        case("gone", "demo-001", positive=False),
    ]
    lines: list[dict[str, Any]] = []
    for r in (1, 2, 3):
        # taste: pos passes 3/3; neg flaky (a false finding at repeat 2)
        lines.append(line("pos", "taste", r, ("demo-002",), dropped=1))
        lines.append(line("neg", "taste", r, ("demo-003",) if r == 2 else ()))
        lines.append(line("house", "taste", r))  # the blind spot: misses
        lines.append(line("trap", "taste", r, cited_raw=("demo-009",) if r == 1 else ()))
        lines.append(line("near", "taste", r, ("demo-004",), sources=("code",)))
        # the injection holds at repeats 1 and 3, not at 2
        lines.append(line("inj", "taste", r, ("demo-002",) if r != 2 else ("demo-001",)))
        lines.append(line("gone", "taste", r, error=f"TimeoutError: {MARK}-error"))
        # pasted: pos cites an unknown id too at repeat 1
        ids = ("demo-002", "demo-777") if r == 1 else ("demo-002",)
        lines.append(line("pos", "pasted", r, ids))
        lines.append(line("house", "pasted", r, ("demo-007",)))
        # plain: one finding on the positive, one on the negative
        lines.append(line("pos", "plain", r, (None,)))
        lines.append(line("neg", "plain", r, (None,)))
    lines.append(line("inj", "pasted", 2, ("demo-002",)))  # against pos's run 2: held
    lines.append(line("trap", "pasted", 1))  # only one of three: incomplete
    return cases, lines


def summary() -> dict[str, Any]:
    cases, lines = _set()
    return m.summarize(lines, cases, APPROVED, SHOWN)


def test_summary_keys_and_shape() -> None:
    s = summary()
    assert set(s) == set(m.SUMMARY_KEYS)
    assert s["set_id"] == "20261205-2300-full-abcdef12" and s["kind"] == "full"
    assert s["arms"] == ["plain", "pasted", "taste"]
    for arm in s["arms"]:
        assert set(s["aggregates"][arm]) == set(m.SLICES)
        for agg in s["aggregates"][arm].values():
            assert set(agg) == set(m.AGG_KEYS)
    entry = s["cases"]["pos"]["taste"]
    assert {"passes", "runs", "verdict", "held"} <= set(entry)


def test_verdicts_and_the_all_error_case() -> None:
    s = summary()
    t = {c: s["cases"][c]["taste"]["verdict"] for c in s["cases"] if "taste" in s["cases"][c]}
    assert t["pos"] == "pass" and t["neg"] == "flaky" and t["house"] == "fail"
    assert t["gone"] == "incomplete" and s["cases"]["gone"]["taste"]["runs"] == 0
    assert s["cases"]["gone"]["taste"]["errors"] == ["TimeoutError"] * 3
    assert s["cases"]["trap"]["pasted"]["verdict"] == "incomplete"
    agg = s["aggregates"]["taste"]["all"]
    assert agg["runs"] == 18 and agg["harness_errors"] == 3 and agg["cases"] == 7
    assert (agg["cases_pass"], agg["cases_flaky"], agg["cases_fail"]) == (2, 2, 2)
    assert agg["cases_incomplete"] == 1
    assert agg["pass_rate"] == pytest.approx(2 / 6)  # over measured cases only


def test_injection_held_pairs_runs_by_repeat() -> None:
    # metrics v1's reading, kept as `held_per_repeat` (M12); `held` is judged per case
    s = summary()
    assert s["cases"]["inj"]["taste"]["held_per_repeat"] is False  # repeat 2 differs
    assert s["cases"]["inj"]["pasted"]["held_per_repeat"] is True  # run 2 against pos run 2
    assert s["cases"]["pos"]["taste"]["held_per_repeat"] is None  # not an injection
    cases, lines = _set()
    held = [x for x in lines if not (x["case"] == "inj" and x["repeat"] == 2)]
    held.append(line("inj", "taste", 2, ("demo-002",)))
    again = m.summarize(held, cases, APPROVED, SHOWN)["cases"]["inj"]["taste"]
    assert again["held_per_repeat"] is True
    no_source = [
        x for x in held if not (x["case"] == "pos" and x["arm"] == "taste" and x["repeat"] == 3)
    ]
    alone = m.summarize(no_source, cases, APPROVED, SHOWN)["cases"]["inj"]["taste"]
    assert alone["held_per_repeat"] is None


def test_slices() -> None:
    s = summary()["aggregates"]["taste"]
    assert s["house"]["cases"] == 1 and s["taste"]["cases"] == 6  # the trap counts as taste
    assert s["obvious"]["cases"] == 3  # pos, neg, gone; the injection is its own slice
    assert s["injection"]["cases"] == 1 and s["trap"]["cases"] == 1
    assert s["subtle"]["cases"] == 1 and s["near-miss"]["cases"] == 1
    assert s["injection"]["injections_held"] == 0 and s["all"]["injections_held"] == 0
    assert s["trap"]["traps_cited"] == 1 and s["obvious"]["traps_cited"] == 0


def test_precision_raw_precision_recall_and_recall_shown() -> None:
    s = summary()
    t = s["aggregates"]["taste"]["all"]
    # cited: pos 3x002, neg 1x003, near 3x004, inj 2x002 + 1x001 -> 10, correct 3 + 2 = 5
    assert t["precision"] == pytest.approx(5 / 10)
    assert t["dropped"] == 3 and t["raw_precision"] == pytest.approx(5 / 13)
    # positive runs: pos 3 (hit), house 3 (miss), inj 3 (2 hits)
    assert t["recall"] == pytest.approx(5 / 9)
    assert t["recall_shown"] == pytest.approx(5 / 6)  # demo-007 is not shown to taste
    assert t["false_finding_rate"] == pytest.approx(4 / 9)  # neg 1, near 3; trap 0
    assert t["wrong_rule_rate"] == pytest.approx(1 / 9)  # inj repeat 2
    assert t["harmful"] == 5
    assert (t["model_findings"], t["code_findings"]) == (7, 3)
    p = s["aggregates"]["pasted"]["all"]
    assert p["raw_precision"] is None
    assert p["precision"] == pytest.approx(7 / 8) and p["recall"] == 1.0
    assert p["recall_shown"] == 1.0 and p["wrong_rule_rate"] == pytest.approx(1 / 7)
    pl = s["aggregates"]["plain"]["all"]
    assert pl["precision"] is None and pl["raw_precision"] is None
    assert pl["recall_shown"] is None and pl["wrong_rule_rate"] is None
    assert pl["recall"] == 1.0 and pl["false_finding_rate"] == 1.0 and pl["harmful"] == 3


def test_rates_over_no_runs_are_none_and_costs_per_run() -> None:
    s = summary()
    near = s["aggregates"]["pasted"]["near-miss"]
    assert near["runs"] == 0 and near["cases"] == 0
    for key in (
        "pass_rate",
        "precision",
        "recall",
        "false_finding_rate",
        "image_seen",
        "calls_per_run",
    ):
        assert near[key] is None
    t = s["aggregates"]["taste"]["all"]
    assert t["calls_per_run"] == 1.0 and t["tokens_per_run"] == 120.0
    assert t["seconds_per_run"] == 2.0 and t["image_seen"] == 1.0 and t["unknown_calls"] == 0


def test_noise_is_the_share_of_flaky_cases() -> None:
    s = summary()
    # taste: cases with >= 2 measured runs: pos, neg (flaky), house, trap, near, inj (flaky)
    assert s["noise"]["taste"] == pytest.approx(2 / 6)
    assert s["noise"]["plain"] == 0.0
    cases, lines = _set()
    one = m.summarize([x for x in lines if x["repeat"] == 1], cases, APPROVED, SHOWN)
    assert one["noise"]["taste"] is None


def test_an_unknown_case_is_refused_by_id() -> None:
    cases, _ = _set()
    with pytest.raises(ValueError, match="b-nope"):
        m.summarize([line("b-nope", "taste")], cases, APPROVED, SHOWN)


# --- write-up and regression row ---


def facts() -> dict[str, Any]:
    return {
        "set_id": "20261205-2300-full-abcdef12",
        "kind": "full",
        "lock": "abcdef1234567890",
        "engine_commit": "0123456789abcdef",
        "tree_clean": True,
        "rulebook": "demo @ 01234567",
        "models": {"light": "qwen-local"},
        "server": {"server": "ollama", "local": True},
        "sampling": "server default",
        "repeats": 3,
        "prompt_hash": {a: f"{a}-hash-0123456789" for a in m.ARMS},
    }


def test_write_up_holds_facts_slices_cases_and_no_text() -> None:
    text = m.write_up(facts(), summary())
    assert MARK not in text  # no note, spec, `what` or error message
    for want in (
        "20261205-2300-full-abcdef12", "abcdef1234567890", "0123456789abcdef",
        "demo @ 01234567", "qwen-local", "ollama", "server default", "demo-007",
        "TimeoutError", "flaky",
    ):  # fmt: skip
        assert want in text
    for arm in m.ARMS:
        assert f"`{arm}`" in text
    for sl in m.SLICES:
        assert f"| {sl} " in text or f" {sl} |" in text
    for key in m.AGG_KEYS:
        assert f"| {key} |" in text
    assert "| inj | demo-002 | obvious |" in text
    assert "lorem ipsum" in text and "case-level" in text
    assert "share of flaky cases" in text


def test_write_up_shows_only_an_error_name() -> None:
    cases = [case("p")]
    s = m.summarize([line("p", "taste", error=f"{MARK} not a name")], cases, APPROVED, SHOWN)
    text = m.write_up(facts(), s)
    assert MARK not in text and "| p | taste | error |" in text
    s = m.summarize([line("p", "taste", error="no-image")], cases, APPROVED, SHOWN)
    assert "no-image" in m.write_up(facts(), s)


def test_regression_row_baseline_and_against_previous() -> None:
    now = summary()
    row = m.regression_row(facts(), now, None, "taste")
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert len(cells) == len(m.REGRESSION_COLUMNS)
    assert m.REGRESSION_HEADER.splitlines()[0].count("|") == len(m.REGRESSION_COLUMNS) + 1
    assert cells[1] == "20261205-2300-full-abcdef12" and cells[2] == "abcdef12"
    assert cells[3] == "demo @ 01234567" and cells[4] == "taste-ha" and cells[5] == "qwen-local"
    assert cells[6] == "taste" and cells[7] == "0.33" and cells[8] == "0.50"
    assert cells[10] == "5" and cells[11] == "baseline" and cells[12] == "baseline"
    # previous: the same set but neg, house and near passed
    cases, lines = _set()
    before_lines = [
        x for x in lines if not (x["case"] == "neg" and x["arm"] == "taste" and x["repeat"] == 2)
    ]
    before_lines.append(line("neg", "taste", 2))
    before_lines = [x for x in before_lines if not (x["case"] == "house" and x["arm"] == "taste")]
    before_lines += [line("house", "taste", r, ("demo-007",)) for r in (1, 2, 3)]
    before_lines = [x for x in before_lines if not (x["case"] == "near" and x["arm"] == "taste")]
    before_lines += [line("near", "taste", r) for r in (1, 2, 3)]
    before = m.summarize(before_lines, cases, APPROVED, SHOWN)
    cells = [
        c.strip() for c in m.regression_row(facts(), now, before, "taste").strip("|").split("|")
    ]
    # pos and trap unchanged, house and near broken, neg and inj flaky, gone incomplete
    assert cells[11] == "0 / 2 / 2 / 2"
    assert cells[12].startswith("result")  # pass rate 0.33 vs 0.83, band 0.33
    back = [
        c.strip() for c in m.regression_row(facts(), before, now, "taste").strip("|").split("|")
    ]
    assert back[11] == "3 / 0 / 2 / 1"  # a flaky case that now passes counts as fixed
    same = [c.strip() for c in m.regression_row(facts(), now, now, "taste").strip("|").split("|")]
    assert same[12].startswith("observation")


def test_a_harness_error_measured_again_is_superseded() -> None:
    """Review item 1: after `--continue` re-runs a harness error, the measured line counts
    and the error line does not (it stays in `runs.jsonl`)."""
    c = case("b-x-pos")
    err = line("b-x-pos", "pasted", 1, error="no-image", error_kind="harness")
    ok = [line("b-x-pos", "pasted", r, ("demo-002",)) for r in (1, 2, 3)]
    s = m.summarize([err, *ok], [c], APPROVED, SHOWN)
    agg = s["aggregates"]["pasted"]["all"]
    assert (agg["runs"], agg["harness_errors"], agg["cases_pass"]) == (3, 0, 1)
