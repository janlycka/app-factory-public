"""X11, hard rule 11: the loop and stall guard between an outside builder's invocations,
over the whole run (ADR-017 section 5.3). Stop cases only.

The trace is seeded from earlier builds' `outside.trace`; `loop:file` stops when a file
returns twice to an earlier content across rounds; `loop:call` stops at the third
identical message with no changed file between; `stall` stops after 6 probed invocations
with no new criterion. Each stop is `GuardStopError` with the fixed reason and a
`guard_stop` event.

Switch-off: `off_rule11_guard` (`EXTRA_TARGETS` in `test_switch_off.py`): every test here
goes red. The near misses are in `test_m11_x11b_near_miss.py`.
"""

import hashlib
from pathlib import Path
from typing import Any

import pytest

from app_factory import outside_builder
from app_factory.errors import GuardStopError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    Harness,
    approve,
    engine_for,
    oc_step,
    oc_text,
    settings_for,
    stand_in,
    write_page,
)


def _page(version: str) -> list[list[Any]]:
    return [write_page(f"<h1>[c01] {version}</h1>"), oc_text("done"), oc_step()]


def _stopped(tmp_path: Path, plan: list[list[list[Any]]]) -> tuple[Any, list[dict[str, Any]], int]:
    fake = stand_in(tmp_path / "bin", plan)
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", approve(), "t")
        events = [e.data for e in engine.record.events_after(0, run_id) if e.type == "guard_stop"]
        return view, events, fake.count
    finally:
        engine.close()


def test_loop_file_across_rounds(tmp_path: Path) -> None:
    view, events, count = _stopped(tmp_path, [_page("A"), _page("B"), _page("A"), _page("B")])
    assert view.summary.status == "stopped"
    assert view.summary.stop_reason == "loop: a file went back to an earlier state twice"
    assert [e["kind"] for e in events] == ["loop:file"]
    assert count == 4  # round 0's two invocations, round 1's two: the trace spans the run


def test_stall_after_six_invocations_without_a_new_criterion(tmp_path: Path) -> None:
    plan = [[["write", "notes.txt", f"v{i}"], oc_text("done"), oc_step()] for i in range(8)]
    view, events, count = _stopped(tmp_path, plan)
    assert view.summary.stop_reason == "stall: 6 steps with no new criterion passing"
    assert [e["kind"] for e in events] == ["stall"]
    assert count == 6


def _fact(message: str, changed: dict[str, str] | None = None) -> dict[str, Any]:
    return {"message": message, "changed": changed or {}, "passing": [], "failed": [], "total": 8}


def test_loop_call_at_the_third_identical_message(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[oc_text("nothing to do"), oc_step()]])
    h = Harness(settings_for(tmp_path, fake.program))
    req = h.request(round=2)
    sha = hashlib.sha256(outside_builder.message(req).encode("utf-8")).hexdigest()
    builds = [{"outside": {"trace": [_fact(sha)]}}, {"outside": {"trace": [_fact(sha)]}}]
    earlier = outside_builder.earlier_traces(builds)
    builder = OutsideBuilder("opencode", fake.program.resolve(), h.settings, earlier=earlier)
    with pytest.raises(GuardStopError) as stop:
        builder.build(req)
    assert stop.value.kind == "loop:call"
    assert stop.value.reason == "loop: the same tool call 3 times"
    assert fake.count == 1
    assert h.steps[-1]["guard"] == "loop:call"
