"""M21 R2: ten overlapping scripted runs keep their own files, records and caps."""

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest

from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.plugs import BuildRequest
from app_factory.runner import Engine, auto_approve

RUN_COUNT = 10
IDEAS = [f"A todo app for team {i:02}" for i in range(RUN_COUNT)]
CAPPED_IDEA = IDEAS[0]


def test_ten_scripted_runs_keep_apart(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # This script supplies token counts so each run books a nonzero cost without a live call.
    engine = Engine(replace(tmp_settings, mode="scripted", scenario="priced"))
    start_together = Barrier(RUN_COUNT, timeout=20)
    build_together = Barrier(RUN_COUNT, timeout=20)
    create_run = engine.record.create_run
    scripted_build = engine.plugs.builder.build
    # The low cap leaves room for the first build and stops at the following stage.
    low_cap = replace(tmp_settings.caps, max_steps=6)

    def create_with_cap(
        run_id: str, idea: str, caps: Caps, **kwargs: Mapping[str, str] | None
    ) -> str:
        return create_run(run_id, idea, low_cap if idea == CAPPED_IDEA else caps, **kwargs)

    def build(req: BuildRequest) -> dict[str, Any]:
        if req.round == 0:
            marker = req.workspace / f"owner-{req.run_id}.txt"
            marker.write_text(req.run_id, encoding="utf-8")
            # Look while all ten builds are active and all ten markers exist.
            build_together.wait()
            assert list(req.workspace.glob("owner-*.txt")) == [marker]
            assert marker.read_text(encoding="utf-8") == req.run_id
        return scripted_build(req)

    def run(idea: str) -> str:
        start_together.wait()
        run_id = engine.start(idea, source=idea)
        auto_approve(engine, run_id, by=idea)
        return run_id

    monkeypatch.setattr(engine.record, "create_run", create_with_cap)
    monkeypatch.setattr(engine.plugs.builder, "build", build)
    try:
        with ThreadPoolExecutor(max_workers=RUN_COUNT) as pool:
            futures = [pool.submit(run, idea) for idea in IDEAS]
            run_ids = [future.result(timeout=45) for future in futures]

        assert len(set(run_ids)) == RUN_COUNT
        assert {summary.run_id for summary in engine.runs()} == set(run_ids)
        for idea, run_id in zip(IDEAS, run_ids, strict=True):
            capped = idea == CAPPED_IDEA
            status, reason = ("stopped", "cap:steps") if capped else ("delivered", None)
            view = engine.view(run_id)
            snapshot = engine.state(run_id)
            state = snapshot.values
            assert (view.summary.status, view.summary.stop_reason) == (status, reason)
            assert view.summary.idea == idea
            assert view.waiting_for is None and snapshot.next == ()
            assert (state["run_id"], state["idea"]) == (run_id, idea)
            assert state.get("stop_reason") == reason

            workspace = Path(state["workspace"])
            assert workspace == tmp_settings.workspaces_dir.resolve() / run_id
            assert (workspace / "index.html").is_file()
            marker = workspace / f"owner-{run_id}.txt"
            assert list(workspace.glob("owner-*.txt")) == [marker]
            assert marker.read_text(encoding="utf-8") == run_id
            if not capped:
                assert Path(state["delivered"]["workspace"]) == workspace

            events = engine.record.events_after(0, run_id)
            assert {event.run_id for event in events} == {run_id}
            assert [e.data for e in events if e.type == "run_started"] == [{"source": idea}]
            approvals = [e.data["by"] for e in events if e.type == "approval_given"]
            assert approvals == ([idea] if capped else [idea, idea])
            assert [e.data for e in events if e.type == "run_stopped"] == (
                [{"reason": reason}] if capped else []
            )
            assert [e.data for e in events if e.type == "run_finished"] == [{"outcome": status}]

            usage = engine.record.usage(run_id)
            caps = engine.record.caps(run_id)
            assert caps == (low_cap if capped else tmp_settings.caps)
            assert usage.steps == len(view.stages) == sum(e.type == "stage_started" for e in events)
            if capped:
                assert usage.steps == caps.max_steps + 1  # Includes the stage marked capped.
                assert view.stages[-1].outcome == "capped"
            else:
                assert low_cap.max_steps < usage.steps < caps.max_steps
            assert (usage.unknown_calls, usage.failed_attempts) == (0, {})
            model_events = [e.data for e in events if e.type == "model_call"]
            expected_roles = ["shape", "overview", "layouts", "builder:r0"]
            if not capped:
                expected_roles += ["reviewer:r0", "builder:r1", "reviewer:r1"]
            assert [event["role"] for event in model_events] == expected_roles
            assert [call["role"] for call in engine.record.model_calls(run_id)] == expected_roles
            costs = [event["cost_usd"] for event in model_events]
            assert all(cost > 0 for cost in costs)
            assert usage.cost_known_usd == pytest.approx(sum(costs))
    finally:
        engine.close()
