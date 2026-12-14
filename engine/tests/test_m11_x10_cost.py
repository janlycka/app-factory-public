"""X10, hard rule 7: what an outside builder reported is booked, unknown never 0 (ADR-017
section 6).

OpenCode: one `model_calls` row per `step_finish` (role `builder:r<n>:o<i>:s<k>`, server
`outside`), `reported` when `part.cost > 0`; a cost of 0 is `0.0`, `local` only when the
endpoint was pinned to a local engine server, else unknown; missing is unknown. Claude
Code: the `result` line gives one `reported` row with `total_cost_usd` (and `unseen` says
a subscription's figure is notional); without it one unknown row per `assistant` line. No
call reported: one unknown row. Non-JSON and over-long lines are skipped. Unknown rows
count `UNKNOWN_CALL_WORST_USD` each in `check_budget`; the budget is checked before an
invocation (a run at `cap:cost` starts no process).
"""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from app_factory import caps, outside_builder
from app_factory.caps import Caps
from app_factory.config import ModelServer
from app_factory.errors import CapReachedError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    DONE_TEXT,
    Harness,
    approve,
    cc_assistant,
    cc_result,
    engine_for,
    oc_step,
    oc_text,
    settings_for,
    stand_in,
    write_page,
)

LOCAL = ModelServer("custom", "http://127.0.0.1:8080/v1", "claude-opus", "claude-haiku")


def _rows(h: Harness) -> list[tuple[Any, ...]]:
    return [
        (c.role, c.server, c.model_id, c.cost_usd, c.cost_status, c.input_tokens, c.output_tokens)
        for c in h.sink.calls
    ]


def _build(
    tmp_path: Path,
    lines: list[list[Any]],
    kind: str = "opencode",
    server: ModelServer | None = None,
) -> tuple[Harness, dict[str, Any]]:
    fake = stand_in(tmp_path / "bin", [[write_page(), *lines]], kind=kind)
    h = Harness(settings_for(tmp_path, fake.program))
    builder = OutsideBuilder(kind, fake.program.resolve(), h.settings, server=server)
    return h, builder.build(h.request(round=1))


def test_opencode_books_one_row_per_step(tmp_path: Path) -> None:
    h, result = _build(
        tmp_path,
        [oc_step(100, 10, 0.002, cache_read=5, cache_write=1, reasoning=3), oc_step(50, 5, 0.0),
         oc_step(7, 1, None), oc_text(DONE_TEXT)],
    )  # fmt: skip
    assert _rows(h) == [
        ("builder:r1:o1:s1", "outside", "opencode", 0.002, "reported", 106, 13),
        ("builder:r1:o1:s2", "outside", "opencode", None, "unknown", 50, 5),
        ("builder:r1:o1:s3", "outside", "opencode", None, "unknown", 7, 1),
    ]
    inv = result["outside"]["invocations"][0]
    assert (inv["calls"], inv["input_tokens"], inv["output_tokens"]) == (3, 163, 19)
    assert (inv["cost_usd"], inv["cost_status"]) == (None, "unknown")
    assert result["outside"]["pinned"] is False


def test_a_zero_is_local_only_when_the_endpoint_was_pinned(tmp_path: Path) -> None:
    h, result = _build(tmp_path, [oc_step(100, 10, 0.0), oc_text(DONE_TEXT)], server=LOCAL)
    assert [(c.cost_usd, c.cost_status) for c in h.sink.calls] == [(0.0, "local")]
    assert result["outside"]["pinned"] is True
    inv = result["outside"]["invocations"][0]
    assert (inv["cost_usd"], inv["cost_status"]) == (0.0, "local")


def test_claude_code_result_line_is_one_reported_row(tmp_path: Path) -> None:
    h, result = _build(
        tmp_path, [cc_assistant("a"), cc_assistant("b"), cc_result(DONE_TEXT, 0.05, 900, 80)],
        kind="claude-code",
    )  # fmt: skip
    assert _rows(h) == [("builder:r1:o1:s1", "outside", "claude-code", 0.05, "reported", 900, 80)]
    assert result["outside"]["invocations"][0]["calls"] == 2
    unseen = result["outside"]["unseen"]
    assert unseen == list(outside_builder.UNSEEN["claude-code"])
    assert any("subscription" in line and "not what you pay" in line for line in unseen)


def test_claude_code_without_a_result_line_is_unknown_per_assistant(tmp_path: Path) -> None:
    h, result = _build(tmp_path, [cc_assistant("a"), cc_assistant(DONE_TEXT)], kind="claude-code")
    assert [(c.role, c.cost_usd, c.cost_status) for c in h.sink.calls] == [
        ("builder:r1:o1:s1", None, "unknown"),
        ("builder:r1:o1:s2", None, "unknown"),
    ]
    inv = result["outside"]["invocations"][0]
    assert inv["input_tokens"] is None and inv["cost_status"] == "unknown"
    assert result["summary"] == DONE_TEXT


def test_no_call_reported_is_one_unknown_row(tmp_path: Path) -> None:
    h, _ = _build(tmp_path, [])
    assert [(c.role, c.outcome, c.cost_status) for c in h.sink.calls] == [
        ("builder:r1:o1:s1", "ok", "unknown")
    ]


def test_lines_that_are_not_json_or_too_long_are_skipped(tmp_path: Path) -> None:
    huge = '{"type": "step_finish", "part": {"cost": 9.0, "pad": "' + "x" * (1 << 20) + '"}}'
    h, _ = _build(
        tmp_path,
        [["raw", "not json at all"], ["raw", "[1, 2]"], ["raw", huge], oc_step(10, 1, 0.001)],
    )
    assert [(c.cost_usd, c.cost_status) for c in h.sink.calls] == [(0.001, "reported")]


def test_unknown_rows_count_against_the_cap_and_stop_the_next_invocation(
    tmp_path: Path,
) -> None:
    """Each unknown row counts $0.50: two false claims with two unknown steps each reach
    the $2.00 cap, so round 1 starts no process and the run stops at `cap:cost`."""
    lines = [write_page("<h1>[c01]</h1>"), oc_step(10, 1, None), oc_step(10, 1, None)]
    fake = stand_in(tmp_path / "bin", [lines])
    settings = dataclasses.replace(
        settings_for(tmp_path, fake.program), caps=Caps(max_cost_usd=2.0)
    )
    engine = engine_for(settings)
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", approve(), "t")
        assert view.summary.stop_reason == "cap:cost"
        usage = engine.record.usage(run_id)
        assert usage.unknown_calls == 4 and usage.cost_known_usd == 0.0
        assert caps.check_budget(engine.record.caps(run_id), usage) == "cap:cost"
        assert fake.count == 2  # both invocations of round 0, none after
    finally:
        engine.close()


def test_the_budget_is_checked_before_an_invocation(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[write_page(), oc_step()]])
    h = Harness(settings_for(tmp_path, fake.program))
    h.sink.reason = "cap:cost"
    with pytest.raises(CapReachedError) as stop:
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert stop.value.reason == "cap:cost"
    assert fake.count == 0 and h.sink.calls == []
    h.sink.reason = None
    with pytest.raises(CapReachedError) as late:
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(
            h.request(room=lambda: (0.0, 1.0))
        )
    assert late.value.reason == "cap:time" and fake.count == 0
