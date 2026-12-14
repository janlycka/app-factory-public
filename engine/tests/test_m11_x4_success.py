"""X4: success (ADR-017 sections 5.2, 6.1). A stand-in that writes a page passing every
criterion and exits 0 gives `status: done`, one `build_steps` row with `tools ["outside"]`
and the probe's counts, a `build_progress` event, `outside.invocations[0]` with exit 0,
seconds, calls, tokens and cost read from its JSON lines (OpenCode and Claude Code
shapes), the summary and assumptions from its last text; the run goes on through checks
and review to the result approval, and is delivered."""

from pathlib import Path

import pytest

from app_factory import outside_builder
from outside_fakes import (
    DONE_TEXT,
    cc_assistant,
    cc_result,
    engine_for,
    oc_step,
    oc_text,
    outside_of,
    settings_for,
    stand_in,
    write_page,
)

OC_PLAN = [[write_page(), oc_text("working"), oc_step(100, 20, 0.001), oc_text(DONE_TEXT),
            oc_step(200, 30, 0.002, reasoning=5, cache_read=50)]]  # fmt: skip
CC_PLAN = [[write_page(), cc_assistant("working"), cc_assistant("still"),
            cc_result(DONE_TEXT, 0.03, 300, 40)]]  # fmt: skip


@pytest.mark.parametrize(
    ("kind", "plan", "calls", "tokens", "cost"),
    [
        ("opencode", OC_PLAN, 2, (350, 55), 0.003),
        ("claude-code", CC_PLAN, 2, (300, 40), 0.03),
    ],
)
def test_success_is_done_and_the_run_reaches_the_result_approval(
    tmp_path: Path,
    kind: str,
    plan: list[list[list[object]]],
    calls: int,
    tokens: tuple[int, int],
    cost: float,
) -> None:
    fake = stand_in(tmp_path / "bin", plan, kind=kind)
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", {**_approve(kind)}, "t")
        assert view.waiting_for == "result"
        assert fake.count == 1

        build = engine.state(run_id).values["builds"][-1]
        assert build["status"] == "done"
        assert build["summary"] == DONE_TEXT
        assert build["assumptions"] == ["one page is enough"]
        assert build["files"] == ["index.html"]

        rows = engine.record.build_steps(run_id)
        assert len(rows) == 1
        (row,) = rows
        assert row["tools"] == ["outside"] and row["checks"] == []
        assert row["probed"] == 1 and row["passed"] == row["total"] == 8
        assert row["false_done"] == 0 and row["wrote"] == 1
        events = engine.record.events_after(0, run_id)
        progress = [e.data for e in events if e.type == "build_progress"]
        assert progress == [{"round": 0, "step": 1, "passed": 8, "total": 8}]

        outside = outside_of(engine, run_id)
        assert outside["builder"] == kind
        assert outside["version"] == "9.9.9 (stand-in)"
        (inv,) = outside["invocations"]
        assert inv["n"] == 1 and inv["exit"] == 0 and inv["killed"] is False
        assert isinstance(inv["seconds"], float) and inv["seconds"] >= 0
        assert inv["calls"] == calls
        assert (inv["input_tokens"], inv["output_tokens"]) == tokens
        assert inv["cost_usd"] == pytest.approx(cost)
        assert inv["cost_status"] == "reported"
        assert outside["unseen"] == list(outside_builder.UNSEEN[kind])

        booked = [c for c in engine.record.model_calls(run_id) if c["stage"] == "build"]
        assert all(c["server"] == "outside" and c["model_id"] == kind for c in booked)
        assert sum(c["cost_usd"] for c in booked) == pytest.approx(cost)
        stages = [(s.stage, s.outcome) for s in engine.record.stages(run_id)]
        assert ("checks", "ok") in stages and ("review", "ok") in stages

        done = engine.answer(run_id, "result", {"decision": "accept"}, "t")
        assert done.summary.status == "delivered"
    finally:
        engine.close()


def _approve(kind: str) -> dict[str, object]:
    return {
        "decision": "approve",
        "criteria": ["c01", "c02", "c03"],
        "builder": kind,
        "builder_warning_shown": True,
    }
