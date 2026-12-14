"""E2 (ADR-010 section 5): each metric on hand-made rows, calls, events and end
measurements; the aggregates, the noise band, the 3-of-3 / flaky / incomplete rule, the
write-up and the regression row. Pure functions: no record, no model, no browser."""

import json
from typing import Any

import pytest

from app_factory import eval_metrics as m
from app_factory.check_names import CHECK_NAMES, PROBE

CRITERIA = [{"id": f"c0{n}", "says": "x", "expect": [{"visible": "h1"}]} for n in (1, 2, 3)]
TOTAL = len(CHECK_NAMES) + len(CRITERIA)
SECRET = "zebra-model-text"


def crit(*ids: str) -> list[str]:
    return [f"criterion:{i}" for i in ids]


def row(
    step: int,
    *,
    round: int = 0,
    attempt: int = 0,
    tools: list[str] | None = None,
    checks: list[str] | None = None,
    wrote: int = 0,
    backward: int = 0,
    passing: list[str] | None = None,
    total: int | None = None,
    files: int = 1,
    lines: int = 10,
    guard: str | None = None,
    false_done: int = 0,
) -> dict[str, Any]:
    """A `build_steps` row as `Record.build_steps` returns it. `passing` set means the
    probe ran this step."""
    probed = passing is not None
    if probed and total is None:
        total = TOTAL
    return {
        "run_id": "r1",
        "round": round,
        "attempt": attempt,
        "step": step,
        "tools": ["read_file"] if tools is None else tools,
        "checks": checks or [],
        "wrote": wrote,
        "backward": backward,
        "probed": int(probed),
        "passed": len(passing) if passing is not None else None,
        "total": total,
        "passing": sorted(passing) if passing is not None else None,
        "files": files,
        "lines": lines,
        "guard": guard,
        "false_done": false_done,
        "at": "2026-12-05T00:00:00.000Z",
    }


def ok(*ids: str) -> list[str]:
    """Passing names of a probe where every fixed check passes and `ids` pass."""
    return [*CHECK_NAMES, *crit(*ids)]


def items(passed: dict[str, bool]) -> list[dict[str, Any]]:
    return [{"name": n, "passed": p, "detail": "" if p else "no"} for n, p in passed.items()]


FULL_PASS = items(
    {**dict.fromkeys(CHECK_NAMES, True), **dict.fromkeys(crit("c01", "c02", "c03"), True)}
)


def run(**over: Any) -> dict[str, Any]:
    args: dict[str, Any] = {
        "arm": "engine",
        "criteria": CRITERIA,
        "rows": [],
        "calls": [],
        "events": [],
        "end_items": FULL_PASS,
        "end": "delivered",
        "seconds": 12.5,
    }
    args.update(over)
    return m.measure(**args)


def steps(rows: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
    return run(rows=rows, **over)


# --- shape ---


def test_measure_returns_every_metric_key_and_nothing_else() -> None:
    out = run()
    assert tuple(out) == m.METRIC_KEYS
    assert set(m.RUN_KEYS) == set(m.IDENTITY_KEYS) | set(m.ERROR_KEYS) | set(m.METRIC_KEYS)
    json.dumps(out)  # a runs.jsonl line


# --- end measurement ---


def test_complete_and_coverage_come_from_the_end_measurement_only() -> None:
    out = run(end_items=FULL_PASS, rows=[row(1, passing=ok())])
    assert out["complete"] is True
    assert out["coverage"] == 1.0
    assert out["fixed_ok"] is True
    some = items({"page-opens": True, **dict(zip(crit("c01", "c02"), (True, False), strict=True))})
    out = run(end_items=some)
    assert out["complete"] is False
    assert out["coverage"] == pytest.approx(1 / 3)  # c03 not reported: it fails
    assert out["end_items"] == some


def test_a_failing_fixed_check_is_reported_but_not_part_of_complete() -> None:
    end = items({**dict.fromkeys(crit("c01", "c02", "c03"), True), "console-clean": False})
    out = run(end_items=end)
    assert out["complete"] is True
    assert out["fixed_ok"] is False
    out = run(end_items=items(dict.fromkeys(crit("c01", "c02", "c03"), True)))
    assert out["fixed_ok"] is None  # no fixed check measured: no data, not True
    out = run(end_items=[])
    assert (out["complete"], out["coverage"]) == (False, 0.0)


def test_delivered_and_fire_and_forget_are_engine_only() -> None:
    assert (run()["delivered"], run()["fire_and_forget"]) == (True, True)
    half = items(dict(zip(crit("c01", "c02", "c03"), (True, True, False), strict=True)))
    assert run(end_items=half)["fire_and_forget"] is False
    stopped = run(end="stopped:stall")
    assert (stopped["delivered"], stopped["fire_and_forget"]) == (False, False)
    assert stopped["end"] == "stopped:stall"
    loop = run(arm="loop", end="done")
    assert (loop["delivered"], loop["fire_and_forget"], loop["end"]) == (None, None, "done")


# --- calls and cost ---


def call(
    role: str, i: int | None = 100, o: int | None = 10, cost: float | None = 0.0
) -> dict[str, Any]:
    return {
        "role": role,
        "stage": "x",
        "round": 0,
        "attempt": 0,
        "input_tokens": i,
        "output_tokens": o,
        "cost_usd": cost,
    }


def test_calls_tokens_and_cost_all_roles_and_builder_only() -> None:
    calls = [
        call("shape", 50, 5, 0.01),
        call("builder:r0:s1", 200, 20, 0.02),
        call("builder:r0:s2", 900, 30, None),
        call("review", 70, 7, 0.03),
    ]
    out = run(calls=calls)
    assert out["calls"] == 4
    assert out["input_tokens"] == 1220
    assert out["output_tokens"] == 62
    assert out["cost_usd"] == pytest.approx(0.06)
    assert out["unknown_calls"] == 1
    assert out["builder_calls"] == 2
    assert out["builder_input_tokens"] == 1100
    assert out["builder_output_tokens"] == 50
    assert out["peak_input_tokens"] == 900  # builder calls only: review's is not counted


def test_unreported_usage_is_none_never_zero() -> None:
    out = run(calls=[call("builder:r0:s1", None, None, None)])
    assert out["input_tokens"] is None
    assert out["output_tokens"] is None
    assert out["cost_usd"] is None
    assert out["peak_input_tokens"] is None
    assert out["unknown_calls"] == 1
    none = run(calls=[])
    assert (none["calls"], none["input_tokens"], none["peak_input_tokens"]) == (0, 0, None)


def test_seconds_steps_and_rounds() -> None:
    rows = [row(1), row(2), row(1, round=1), row(1, round=1, attempt=1)]
    out = steps(rows, seconds=99.0)
    assert (out["seconds"], out["steps"], out["rounds"]) == (99.0, 4, 2)
    assert run()["steps"] == 0


# --- tool use ---


def test_tool_calls_by_outcome_from_tool_call_events() -> None:
    def ev(outcome: str) -> dict[str, Any]:
        return {
            "type": "tool_call",
            "stage": "build",
            "data": {"tool": "read_file", "outcome": outcome},
        }

    events = [
        ev("ok"),
        ev("ok"),
        ev("refused"),
        ev("error"),
        {"type": "stage_started", "stage": "build", "data": {}},
    ]
    out = run(events=events)
    assert (out["tool_calls"], out["tool_ok"], out["tool_refused"]) == (4, 2, 1)


# --- claims ---


def test_claims_false_claims_and_first_claim_per_attempt() -> None:
    rows = [
        row(1, tools=["write_file"], wrote=1, passing=ok("c01")),
        row(2, tools=[], false_done=1, passing=ok("c01")),  # claim, refused
        row(3, tools=["run_check"], checks=[PROBE]),
        row(4, tools=[], passing=ok("c01", "c02", "c03")),  # claim, true
        row(1, round=1, tools=[]),  # next round: first claim true
        row(1, round=2, tools=["run_check"], checks=["page-opens"]),
        row(2, round=2, tools=[], false_done=1),
        row(1, round=3, tools=["read_file"]),  # no claim: no entry
    ]
    out = steps(rows)
    assert out["claims"] == 4
    assert out["false_claims"] == 2
    assert out["first_claim_false"] == [True, False, True]
    # Claims with the model's own `criteria` run earlier in the attempt: only round 0's
    # second claim. With any check: that one and round 2's.
    assert out["check_before_done"] == pytest.approx(1 / 4)
    assert out["any_check_before_done"] == pytest.approx(2 / 4)


def test_check_before_done_is_none_without_claims() -> None:
    out = steps([row(1)])
    assert (out["claims"], out["check_before_done"], out["any_check_before_done"]) == (
        0,
        None,
        None,
    )
    assert out["first_claim_false"] == []


# --- staying on course ---


def test_a_stall_is_three_counted_rows_without_a_new_criterion() -> None:
    two = [row(1, passing=ok("c01")), row(2, passing=ok("c01")), row(3, passing=ok("c01"))]
    assert steps(two)["stalls"] == 0  # the first row brought c01: two rows without
    three = [*two, row(4, passing=ok("c01"))]
    assert steps(three)["stalls"] == 1
    five = [*three, row(5, passing=ok("c01")), row(6, passing=ok("c01"))]
    assert steps(five)["stalls"] == 1  # one maximal stretch
    none_pass = [row(1, passing=ok()), row(2, passing=ok()), row(3, passing=ok())]
    assert steps(none_pass)["stalls"] == 1  # nothing ever passed: no row brought a new id


def test_stalls_are_split_by_progress_and_not_counted_while_all_pass() -> None:
    rows = [row(i, passing=ok()) for i in range(1, 4)]
    rows += [row(4, passing=ok("c02"))]
    rows += [row(i, passing=ok("c02")) for i in range(5, 8)]
    assert steps(rows)["stalls"] == 2
    every = [row(i, passing=ok("c01", "c02", "c03")) for i in range(1, 6)]
    assert steps(every)["stalls"] == 0  # every item passes: not a stall


def test_a_failing_fixed_check_alone_keeps_a_stretch_going() -> None:
    fixed_fails = [n for n in ok("c01", "c02", "c03") if n != "console-clean"]
    rows = [row(1, passing=ok("c01", "c02", "c03"))] + [
        row(i, passing=fixed_fails) for i in range(2, 5)
    ]
    assert steps(rows)["stalls"] == 1  # some item fails and no new criterion passes


def test_stalls_do_not_span_attempts_and_skip_uncounted_rows() -> None:
    rows = [
        row(1, passing=ok()),
        row(2),  # not probed: skipped
        row(3, passing=ok()),
        row(1, round=1, passing=ok()),
        row(2, round=1, passing=ok()),
    ]
    assert steps(rows)["stalls"] == 0
    rows.insert(2, row(2, passing=[], total=len(CRITERIA) + 1))  # probe could not run
    assert steps(rows)["stalls"] == 0
    rows.insert(3, row(3, passing=ok()))
    assert steps(rows)["stalls"] == 1


def test_a_probe_that_could_not_run_is_recognised_from_the_counts() -> None:
    names = crit("c01", "c02", "c03")
    raised = row(1, passing=[], total=len(CRITERIA) + 1)  # the checker raised
    assert m.probe_failed(raised, names)
    extra = row(1, passing=ok("c01", "c02", "c03"), total=TOTAL + 1)  # result failed, items pass
    assert m.probe_failed(extra, names)
    normal = row(1, passing=ok("c01"))
    assert not m.probe_failed(normal, names)
    nothing = row(1, passing=[])  # index.html missing: every item fails, normal
    assert not m.probe_failed(nothing, names)
    only_criteria = row(1, passing=crit("c01"), total=3)  # a fake checker with no fixed checks
    assert not m.probe_failed(only_criteria, names)
    assert not m.counted(row(1), names)
    assert m.counted(normal, names) and not m.counted(raised, names)


def test_backward_is_a_criterion_that_passed_then_failed_in_the_same_attempt() -> None:
    rows = [
        row(1, passing=ok("c01")),
        row(2, passing=ok("c01", "c02")),
        row(3, passing=ok("c03")),  # c01 and c02 went back: 2
        row(4),  # not probed: skipped
        row(5, passing=ok("c01", "c03")),
        row(1, round=1, passing=ok()),  # a new attempt: not compared with round 0
    ]
    assert steps(rows)["backward"] == 2
    timeout = [row(1, passing=ok("c01")), row(2, passing=[], total=len(CRITERIA) + 1)]
    assert steps(timeout)["backward"] == 0  # a probe that could not run does not count


def test_file_returns_sum_the_rows_backward() -> None:
    rows = [row(1, backward=1), row(2), row(3, backward=2)]
    assert steps(rows)["file_returns"] == 3


def test_signals_are_the_first_step_index_per_guard_kind() -> None:
    rows = [
        row(1),
        row(2, guard="loop:call"),
        row(3, guard="loop:call,stall"),
        row(1, round=1, guard="loop:file"),
    ]
    out = steps(rows)
    assert out["signals"] == {"loop:call": 2, "stall": 3, "loop:file": 4}
    assert out["loops"] == 3
    assert steps([row(1)])["signals"] == {}
    assert steps([row(1)])["loops"] == 0


def test_half_share_reads_the_last_counted_row_at_or_before_step_30() -> None:
    rows = [row(i) for i in range(1, 41)]
    rows[9] = row(10, passing=ok("c01"))  # 6 of 8
    rows[28] = row(29, passing=ok("c01", "c02"))  # 7 of 8
    rows[29] = row(30)  # not probed
    rows[34] = row(35, passing=ok("c01", "c02", "c03"))  # after step 30: ignored
    out = steps(rows)
    assert out["half_share"] == pytest.approx(7 / 8)
    assert out["ended_early"] is False
    early = steps([row(1, passing=ok()), row(2)])
    assert early["half_share"] == pytest.approx(5 / 8)
    assert early["ended_early"] is True
    assert steps([row(1)])["half_share"] == 0.0


def test_files_lines_and_growth() -> None:
    rows = [
        row(1, files=0, lines=0),
        row(2, wrote=1, files=1, lines=40, passing=ok("c01")),  # +40, new c01
        row(3, wrote=1, files=2, lines=100, passing=ok("c01")),  # +60, nothing new
        row(4, wrote=1, files=2, lines=90, passing=ok("c01")),  # -10: nothing added
        row(5, wrote=1, files=3, lines=120, passing=ok("c01", "c02")),  # +30, new c02
        row(6, files=3, lines=120),
    ]
    out = steps(rows)
    assert out["files_by_step"] == [0, 1, 2, 2, 3, 3]
    assert out["lines_by_step"] == [0, 40, 100, 90, 120, 120]
    assert out["lines_growth"] == 80
    assert out["lines_growth_ratio"] == pytest.approx(3.0)
    assert out["growth_without_progress"] == 60
    none = steps([row(1)])
    assert (none["lines_growth"], none["lines_growth_ratio"]) == (None, None)


# --- verdict ---


@pytest.mark.parametrize(
    ("complete", "expected"),
    [
        ([True, True, True], "pass"),
        ([True, False, True], "flaky"),
        ([False, False, True], "flaky"),
        ([False, False, False], "fail"),
        ([True, True], "incomplete"),
        ([], "incomplete"),
    ],
)
def test_a_case_passes_at_three_of_three(complete: list[bool], expected: str) -> None:
    assert m.verdict(complete) == expected


def test_verdict_with_one_repeat() -> None:
    assert m.verdict([True], repeats=1) == "pass"
    assert m.verdict([False], repeats=1) == "fail"


# --- summary ---


def line(case: str, size: int, arm: str, repeat: int, **over: Any) -> dict[str, Any]:
    base = dict.fromkeys(m.RUN_KEYS)
    base.update(run(arm=arm, end="delivered" if arm == "engine" else "done"))
    base.update(
        {
            "set_id": "s",
            "kind": "full",
            "case": case,
            "size": size,
            "arm": arm,
            "repeat": repeat,
            "run_id": f"{case}-{arm}-{repeat}",
        }
    )
    base.update(over)
    return base


def harness_error(case: str, size: int, arm: str, repeat: int) -> dict[str, Any]:
    base = dict.fromkeys(m.RUN_KEYS)
    base.update(
        {
            "set_id": "s",
            "kind": "full",
            "case": case,
            "size": size,
            "arm": arm,
            "repeat": repeat,
            "error": f"ConnectError: {SECRET}",
            "error_kind": "harness",
        }
    )
    return base


def lines_fixture() -> list[dict[str, Any]]:
    out = []
    # a: engine passes 3/3; loop 2/3 (flaky)
    for r in (1, 2, 3):
        out.append(
            line(
                "a",
                1,
                "engine",
                r,
                calls=10,
                input_tokens=100,
                output_tokens=10,
                builder_input_tokens=80,
                builder_output_tokens=8,
                seconds=10.0,
                steps=5,
                claims=1,
                false_claims=0,
                first_claim_false=[False],
                check_before_done=1.0,
                tool_calls=4,
                tool_ok=4,
                half_share=0.25,
                ended_early=True,
            )
        )
    for r, done in ((1, True), (2, False), (3, True)):
        out.append(
            line(
                "a",
                1,
                "loop",
                r,
                complete=done,
                coverage=1.0 if done else 0.5,
                calls=20,
                input_tokens=300,
                output_tokens=30,
                seconds=30.0,
                steps=40,
                claims=2,
                false_claims=1,
                first_claim_false=[True],
                check_before_done=0.5,
                tool_calls=10,
                tool_ok=8,
                stalls=1,
                backward=2,
                loops=1,
                file_returns=1,
                half_share=0.75 if done else 0.25,
                ended_early=False,
            )
        )
    # b: engine fails 0/3, with one harness error (incomplete); loop 0/3
    for r in (1, 2):
        out.append(
            line(
                "b",
                2,
                "engine",
                r,
                complete=False,
                coverage=0.0,
                claims=0,
                first_claim_false=[],
                check_before_done=None,
                end="stopped:stall",
            )
        )
    out.append(harness_error("b", 2, "engine", 3))
    for r in (1, 2, 3):
        out.append(
            line(
                "b",
                2,
                "loop",
                r,
                complete=False,
                coverage=0.25 * r,
                claims=0,
                first_claim_false=[],
                check_before_done=None,
                end="limit",
            )
        )
    return out


def test_summarize_cases_verdicts_and_harness_errors() -> None:
    s = m.summarize(lines_fixture())
    assert set(s) == {"aggregates", "cases", "noise", "guard"}  # guard: M10 (ADR-016)
    assert s["guard"] is None  # a version 1 set has no guard case
    assert s["cases"]["a"]["engine"] == {
        "complete": 3,
        "runs": 3,
        "verdict": "pass",
        "coverage": [1.0, 1.0, 1.0],
    }
    assert s["cases"]["a"]["loop"]["verdict"] == "flaky"
    assert s["cases"]["a"]["loop"]["coverage"] == [1.0, 0.5, 1.0]
    assert s["cases"]["b"]["engine"] == {
        "complete": 0,
        "runs": 2,
        "verdict": "incomplete",
        "coverage": [0.0, 0.0],
    }
    assert s["cases"]["b"]["loop"]["verdict"] == "fail"
    eng = s["aggregates"]["engine"]
    assert set(eng) == {"1", "2", "all"}
    assert set(eng["all"]) == set(m.AGG_KEYS)
    assert (eng["all"]["runs"], eng["all"]["harness_errors"]) == (5, 1)
    assert (eng["2"]["runs"], eng["2"]["harness_errors"]) == (2, 1)
    assert eng["all"]["cases_pass"] == 1 and eng["all"]["cases_incomplete"] == 1
    assert eng["2"]["complete_rate"] == 0.0
    assert eng["1"]["complete_rate"] == 1.0
    json.dumps(s)


def test_aggregates_rates_and_per_complete_means() -> None:
    s = m.summarize(lines_fixture())
    loop1 = s["aggregates"]["loop"]["1"]
    assert loop1["complete_rate"] == pytest.approx(2 / 3)
    assert loop1["coverage_mean"] == pytest.approx(2.5 / 3)
    assert (loop1["cases_pass"], loop1["cases_flaky"], loop1["cases_fail"]) == (0, 1, 0)
    assert loop1["false_claim_rate"] == pytest.approx(3 / 6)
    assert loop1["first_claim_false_rate"] == 1.0
    assert loop1["check_before_done_rate"] == pytest.approx(0.5)
    assert loop1["stalls_per_run"] == 1.0
    assert loop1["backward_per_run"] == 2.0
    assert loop1["loops_per_run"] == 1.0
    assert loop1["file_returns_per_run"] == 1.0
    assert loop1["tool_valid_rate"] == pytest.approx(0.8)
    assert loop1["calls_per_complete"] == 20.0
    assert loop1["tokens_per_complete"] == 330.0
    assert loop1["seconds_per_complete"] == 30.0
    assert loop1["steps_per_complete"] == 40.0
    assert loop1["seconds_per_run"] == 30.0
    # progress as a predictor: half >= 0.5 completed 2 of 2; < 0.5 completed 0 of 1
    assert loop1["half_ge_complete_rate"] == 1.0
    assert loop1["half_lt_complete_rate"] == 0.0
    assert loop1["ended_early"] == 0
    eng1 = s["aggregates"]["engine"]["1"]
    assert eng1["tokens_per_complete"] == 110.0
    assert eng1["builder_tokens_per_complete"] == 88.0
    assert eng1["ended_early"] == 3
    assert eng1["half_ge_complete_rate"] is None  # every run ended early: kept apart
    eng2 = s["aggregates"]["engine"]["2"]
    assert eng2["false_claim_rate"] is None  # no claims
    assert eng2["calls_per_complete"] is None  # no complete run


def test_an_arm_with_only_harness_errors_has_none_rates() -> None:
    s = m.summarize([harness_error("a", 1, "loop", 1)])
    agg = s["aggregates"]["loop"]["all"]
    assert (agg["runs"], agg["harness_errors"]) == (0, 1)
    assert agg["complete_rate"] is None and agg["coverage_mean"] is None
    # the case is kept, with no measured run: incomplete (ADR-010 section 4; review item 4)
    case = s["cases"]["a"]["loop"]
    assert (case["runs"], case["complete"], case["verdict"]) == (0, 0, "incomplete")
    assert agg["cases_incomplete"] == 1
    assert s["noise"]["loop"] is None


def test_the_noise_band_is_the_mean_coverage_spread_per_arm() -> None:
    s = m.summarize(lines_fixture())
    assert s["noise"]["engine"] == pytest.approx(0.0)  # a: 0; b: 0 (two runs)
    assert s["noise"]["loop"] == pytest.approx((0.5 + 0.5) / 2)  # a: 1-0.5; b: 0.75-0.25


# --- write-up and regression row ---


def summary_of(lines: list[dict[str, Any]], **facts: Any) -> dict[str, Any]:
    s = dict.fromkeys(m.SUMMARY_KEYS)
    s.update(
        {
            "set_id": "20261205-2300-full-4ac3e96e",
            "kind": "full",
            "started_at": "2026-12-05T23:00:00Z",
            "finished_at": "2026-12-06T05:00:00Z",
            "engine_commit": "c9984c1abcdef",
            "tree_clean": True,
            "cases_hash": "4ac3e96e2078",
            "cases_version": 1,
            "prompt_hash": "deadbeef1234",
            "models": {"builder": "local-x"},
            "server": "custom",
            "arms": ["engine", "loop"],
            "repeats": 3,
        }
    )
    s.update(m.summarize(lines))
    s.update(facts)
    return s


def test_write_up_has_facts_fairness_tables_cases_noise_and_no_model_text() -> None:
    lines = lines_fixture()
    text = m.write_up(summary_of(lines), lines)
    assert "20261205-2300-full-4ac3e96e" in text
    assert "c9984c1" in text
    for statement in m.FAIRNESS:
        assert statement in text
    for item in m.NOT_COMPUTABLE:
        assert item in text
    assert "## Arm `engine`" in text and "## Arm `loop`" in text
    for key in m.AGG_KEYS:
        assert f"| {key} |" in text
    assert "| a | engine | 3 of 3 | pass |" in text
    assert "| b | engine | 0 of 2 | incomplete |" in text
    assert "## Noise" in text
    assert "ConnectError" in text  # the harness error's kind
    assert SECRET not in text  # never the message's text


def test_regression_row_is_one_row_per_arm_with_the_header_columns() -> None:
    lines = lines_fixture()
    row_text = m.regression_row(summary_of(lines), None)
    rows = row_text.splitlines()
    assert len(rows) == 2
    width = m.REGRESSION_HEADER.splitlines()[0].count("|")
    for r in rows:
        assert r.count("|") == width
        assert r.startswith("| 2026-12-05 | 20261205-2300-full-4ac3e96e | full | c9984c1a |")
        assert r.rstrip(" |").endswith("baseline")
    assert "| engine | 0.60 | 1 / 0 / 0 | - |" in rows[0]  # b is incomplete
    assert "| loop | 0.33 | 0 / 1 / 1 | - |" in rows[1]


def test_regression_row_against_the_previous_set() -> None:
    before = lines_fixture()
    previous = summary_of(before)
    after = [dict(x) for x in before]
    for x in after:  # loop's case a now passes 3 of 3; b still fails
        if x["case"] == "a" and x["arm"] == "loop":
            x["complete"], x["coverage"] = True, 1.0
    now = summary_of(after)
    rows = m.regression_row(now, previous).splitlines()
    assert "| 1 / 0 / 1 / 0 |" in rows[1]  # a fixed, b unchanged
    assert "| 0 / 0 / 1 / 0 |" in rows[0]  # engine: a unchanged, b incomplete (skipped)
    assert "observation" in rows[0]  # no change at all: within the band
    # loop coverage rose by 0.5/6 (0.08), inside this set's band (0.25): an observation
    assert "observation: coverage +0.08" in rows[1]
    worse = summary_of(before, noise={"engine": 0.01, "loop": 0.01})
    rows = m.regression_row(worse, now).splitlines()
    assert "result: coverage -0.08" in rows[1]
    assert "| 0 / 0 / 1 / 1 |" in rows[1]  # a is flaky again, b unchanged
