"""ADR-009 section 14 step 0: the shared contract the builders A-D build on. Caps fields
with defaults for old runs, schema 6 (`build_steps`, migration keeps old runs, a replay
writes no second row), `RunView.progress`, the guard stop routed to `stopped` and never
retried, `TableChecker`, the run_check name list."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import nodes
from app_factory.caps import Caps
from app_factory.check_names import CHECK_NAMES, PROBE, TOOL_CHECK_NAMES
from app_factory.config import Settings
from app_factory.errors import EngineError, GuardStopError
from app_factory.nodes import Attempt
from app_factory.plugs import CheckRequest, TableChecker
from app_factory.record import BUILD_STEP_KEYS, SCHEMA_VERSION, open_record
from app_factory.runner import Engine
from app_factory.state import RunState, ShapeReply, SpecAnswer

RUN = "r-20261204-6a0000"


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    engine.record.create_run(RUN, "idea", Caps())
    yield engine
    engine.close()


def row(step: int, **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "step": step,
        "tools": ["write_file"],
        "checks": [],
        "wrote": 1,
        "backward": 0,
        "probed": True,
        "passed": 5,
        "total": 7,
        "passing": ["index-exists", "criterion:c01"],
        "files": 1,
        "lines": 20,
        "guard": None,
        "false_done": 0,
    }
    assert set(base) == set(BUILD_STEP_KEYS)
    base.update(over)
    return base


def test_new_caps_default_for_old_runs() -> None:
    old = Caps.from_dict({"max_steps": 40, "max_builder_calls": 20})
    assert (old.stall_steps, old.repeat_limit) == (6, 3)
    assert Caps.from_dict(Caps(stall_steps=4).to_dict()).stall_steps == 4


def test_probe_is_a_tool_name_but_not_a_fixed_check() -> None:
    assert PROBE == "criteria"
    assert PROBE not in CHECK_NAMES
    assert (*CHECK_NAMES, PROBE) == TOOL_CHECK_NAMES


def test_proposals_and_answers_carry_criteria() -> None:
    raw = [{"says": "a"}, {"says": "b", "expect": "junk", "id": "c09"}]
    reply = ShapeReply.model_validate({"title": "t", "text": "x", "criteria": raw})
    assert reply.criteria == raw  # loose: one bad proposal does not fail the reply
    assert "criteria" not in reply.model_dump()  # the raw list is never stored
    items = ShapeReply.model_json_schema()["properties"]["criteria"]["items"]
    assert items["type"] == "object"  # vendors' strict schemas need a type
    assert SpecAnswer(decision="approve", criteria=["c01"]).criteria == ["c01"]
    assert SpecAnswer(decision="approve").criteria is None


def test_schema_6_migration_keeps_old_runs(tmp_path: Path) -> None:
    assert SCHEMA_VERSION >= 6  # 7 since M7 (ADR-013 section 1)
    path = tmp_path / "old.sqlite"
    rec = open_record(path)
    rec.create_run("r1", "an idea", Caps())
    rec.close()
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE build_steps")
        conn.execute("UPDATE schema_version SET version = 5")
    rec = open_record(path)
    try:
        assert rec.schema_version() == SCHEMA_VERSION
        assert [r.run_id for r in rec.runs()] == ["r1"]
        assert rec.build_steps("r1") == []
        assert rec.progress("r1") is None
    finally:
        rec.close()


def test_build_steps_are_written_once_with_progress_events(engine: Engine) -> None:
    rec = engine.record
    assert rec.add_build_step(RUN, "build", 0, 1, row(1))
    assert not rec.add_build_step(RUN, "build", 0, 1, row(1, passed=6))  # replay
    assert rec.add_build_step(RUN, "build", 0, 1, row(2, probed=False, wrote=0))
    steps = rec.build_steps(RUN)
    assert [s["step"] for s in steps] == [1, 2]
    assert steps[0]["passed"] == 5 and steps[0]["passing"] == ["criterion:c01", "index-exists"]
    progress = [e for e in rec.events_after(0, RUN) if e.type == "build_progress"]
    assert [e.data for e in progress] == [{"round": 0, "step": 1, "passed": 5, "total": 7}]
    assert rec.progress(RUN) == {"passed": 5, "total": 7, "round": 0, "step": 1}
    assert engine.view(RUN).progress == {"passed": 5, "total": 7, "round": 0, "step": 1}
    with pytest.raises(ValueError, match="missing"):
        rec.add_build_step(RUN, "build", 0, 1, {"step": 3})


def _state(engine: Engine) -> RunState:
    update, _ = nodes.intake({"run_id": RUN}, engine.ctx)
    return {"run_id": RUN, "workspace": update["workspace"], "reviews": [], "fix_round": 0}


def test_guard_stop_goes_to_stopped_and_is_not_retried(engine: Engine) -> None:
    calls: list[int] = []

    def work(state: RunState, ctx: nodes.Ctx, at: Attempt) -> nodes.Step:
        calls.append(at.attempt)
        raise GuardStopError("stall", "stall: 6 steps with no new criterion passing", "c02")

    cmd = nodes.run_stage("build", work, _state(engine), engine.ctx)
    assert cmd.goto == "stopped"
    assert cmd.update == {"stop_reason": "stall: 6 steps with no new criterion passing"}
    assert calls == [1]
    (event,) = [e for e in engine.record.events_after(0, RUN) if e.type == "guard_stop"]
    assert event.data == {"kind": "stall", "detail": "c02"}
    assert not isinstance(GuardStopError("stall", "r", "d"), EngineError)


def test_engine_error_still_retries(engine: Engine) -> None:
    def work(state: RunState, ctx: nodes.Ctx, at: Attempt) -> nodes.Step:
        raise EngineError("x")

    assert nodes.run_stage("build", work, _state(engine), engine.ctx).goto == "build"


C = [{"id": "c01"}, {"id": "c02"}]


def _req(ws: Path, only: str | None) -> CheckRequest:
    return CheckRequest(
        run_id=RUN, workspace=ws, round=0, artifacts=ws, data_dir=ws, only=only, criteria=C
    )


def test_table_checker(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>x</h1>")
    checker = TableChecker(
        table=[frozenset(), frozenset({"c01"}), frozenset({"c01", "c02"})],
        fail_fixed={"console-clean": "error"},
    )

    def ids(result: dict[str, Any]) -> list[str]:
        return [i["name"] for i in result["items"] if i["passed"]]

    full0 = checker.check(_req(tmp_path, None))  # before any probe: the first entry
    assert "criterion:c01" not in ids(full0)
    assert "console-clean" not in ids(full0) and not full0["passed"]
    single = checker.check(_req(tmp_path, "page-opens"))
    assert [i["name"] for i in single["items"]] == ["page-opens"] and single["passed"]
    assert checker.probes == 0
    p1, p2, p3, p4 = (checker.check(_req(tmp_path, PROBE)) for _ in range(4))
    assert "criterion:c01" not in ids(p1)
    assert "criterion:c01" in ids(p2) and "criterion:c02" not in ids(p2)
    assert {"criterion:c01", "criterion:c02"} <= set(ids(p3)) and ids(p3) == ids(p4)
    assert ids(checker.check(_req(tmp_path, None))) == ids(p4)
    assert json.dumps(p4)  # JSON-safe


def test_table_checker_empty_table_passes_every_criterion(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>x</h1>")
    result = TableChecker().check(_req(tmp_path, PROBE))
    assert result["passed"] and len(result["items"]) == len(CHECK_NAMES) + 2


def test_checks_stage_passes_plan_criteria(engine: Engine) -> None:
    seen: list[CheckRequest] = []

    class Spy:
        def check(self, req: CheckRequest) -> dict[str, Any]:
            seen.append(req)
            return {"passed": True, "items": [], "screenshot": None}

    engine.ctx.plugs.checker = Spy()
    state = _state(engine)
    state["plan"] = {"criteria": C}
    nodes.checks(state, engine.ctx)
    nodes.checks({**state, "plan": {}}, engine.ctx)  # an old run: no criteria
    assert [r.criteria for r in seen] == [C, []]
