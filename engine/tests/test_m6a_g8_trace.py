"""G8: the trace of a build (ADR-009 section 7). A `build_steps` row after every builder
step (exactly `record.BUILD_STEP_KEYS`), the probe only after a step that changed a file
and at a done claim, one row per step after a replay, `build_progress` events and
`RunView.progress`, and old runs' caps taking the guard's defaults. Also the done check's
edges that do not depend on refusing (an old checker with no items passes)."""

import dataclasses
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import scenarios
from app_factory.builder import BuiltinBuilder
from app_factory.caps import Caps
from app_factory.check_names import CHECK_NAMES, PROBE
from app_factory.config import Settings
from app_factory.plugs import BuildRequest, CheckRequest, TableChecker
from app_factory.record import BUILD_STEP_KEYS
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, call, calls, say
from app_factory.types import ModelCallRecord

APPROVE = {"decision": "approve", "criteria": list(scenarios.GUARD_CRITERIA)}
CRITERIA = [{"id": c, "says": c, "expect": [{"visible": "h1"}]} for c in ("c01", "c02")]


class _Sink:
    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        pass


def _all_pass(name: str) -> dict[str, Any]:
    """A probe where the fixed check and both criteria pass."""
    items = [{"name": n, "passed": True, "detail": ""} for n in ("index-exists",)]
    items += [{"name": f"criterion:{c['id']}", "passed": True, "detail": ""} for c in CRITERIA]
    return {"passed": True, "items": items}


def _req(ws: Path, script: ScriptedModels, rows: list[dict[str, Any]], **kw: Any) -> BuildRequest:
    base: dict[str, Any] = {
        "run_id": "r-20261204-0a0b0c",
        "workspace": ws,
        "spec": {},
        "standards": [],
        "findings": [],
        "round": 0,
        "max_builder_calls": 10,
        "models": script,
        "sink": _Sink(),
        "on_step": rows.append,
        "criteria": CRITERIA,
        "run_check": _all_pass,
    }
    base.update(kw)
    return BuildRequest(**base)


def _table_run_check(ws: Path, table: list[frozenset[str]]) -> tuple[Any, list[str | None]]:
    checker = TableChecker(table=table)
    seen: list[str | None] = []

    def run_check(name: str) -> dict[str, Any]:
        seen.append(name)
        return checker.check(
            CheckRequest(
                run_id="r",
                workspace=ws,
                round=0,
                artifacts=ws,
                data_dir=ws,
                only=name,
                criteria=CRITERIA,
            )
        )

    return run_check, seen


def test_a_row_after_every_step(tmp_path: Path) -> None:
    script = ScriptedModels(
        {
            "builder:r0:s1": call("list_files", {}),
            "builder:r0:s2": call("write_file", {"path": "index.html", "content": "a\nb\n"}),
            "builder:r0:s3": calls(
                ("read_file", {"path": "index.html"}), ("run_check", {"name": "page-opens"})
            ),
            "builder:r0:s4": calls(
                ("write_file", {"path": "app.js", "content": "x"}),
                ("write_file", {"path": "index.html", "content": "a\nb\n"}),
            ),
            "builder:r0:s5": say("done"),
        }
    )
    run_check, seen = _table_run_check(tmp_path, [frozenset({"c01"}), frozenset({"c01", "c02"})])
    rows: list[dict[str, Any]] = []
    result = BuiltinBuilder().build(_req(tmp_path, script, rows, run_check=run_check))
    assert result["status"] == "done"
    assert all(set(r) == set(BUILD_STEP_KEYS) for r in rows)
    assert [r["step"] for r in rows] == [1, 2, 3, 4, 5]
    assert [r["tools"] for r in rows] == [
        ["list_files"],
        ["write_file"],
        ["read_file", "run_check"],
        ["write_file", "write_file"],
        [],
    ]
    assert [r["checks"] for r in rows] == [[], [], ["page-opens"], [], []]
    # app.js is new (changes); index.html is written with the same content (no change)
    assert [r["wrote"] for r in rows] == [0, 1, 0, 1, 0]
    assert [r["probed"] for r in rows] == [False, True, False, True, True]
    assert seen == [PROBE, "page-opens", PROBE, PROBE]  # no probe after a step that wrote nothing
    total = len(CHECK_NAMES) + 2
    assert [(r["passed"], r["total"]) for r in rows] == [
        (None, None),
        (len(CHECK_NAMES) + 1, total),
        (len(CHECK_NAMES) + 1, total),  # reused
        (total, total),
        (total, total),
    ]
    assert rows[0]["passing"] is None
    assert "criterion:c01" in rows[1]["passing"] and "criterion:c02" not in rows[1]["passing"]
    assert [(r["files"], r["lines"]) for r in rows] == [(0, 0), (1, 2), (1, 2), (2, 3), (2, 3)]
    assert [r["guard"] for r in rows] == [None] * 5
    assert [r["false_done"] for r in rows] == [0] * 5
    assert [r["backward"] for r in rows] == [0] * 5


def test_backward_steps_are_counted_in_the_row(tmp_path: Path) -> None:
    script = ScriptedModels(
        {
            **{
                f"builder:r0:s{k}": call("write_file", {"path": "a.js", "content": v})
                for k, v in enumerate("ABA", start=1)
            },
            "builder:r0:s4": say("done"),
        }
    )
    rows: list[dict[str, Any]] = []
    BuiltinBuilder().build(_req(tmp_path, script, rows))
    assert [r["backward"] for r in rows] == [0, 0, 1, 0]
    assert [r["guard"] for r in rows] == [None] * 4


def test_a_checker_that_reports_nothing_never_lets_a_claim_through(tmp_path: Path) -> None:
    """Review finding 3 (5 December): criteria the checker did not report fail as `not
    run`, and a failed result with no items fails; "done" is never taken on trust."""
    script = ScriptedModels({"builder:r0:s1": say("done"), "builder:r0:s2": say("done")})
    rows: list[dict[str, Any]] = []
    refused: list[list[str]] = []
    result = BuiltinBuilder().build(
        _req(
            tmp_path,
            script,
            rows,
            run_check=lambda n: {"passed": False, "items": []},
            on_refused=refused.append,
        )
    )
    assert result["status"] == "incomplete"
    assert refused[0] == ["c01", "c02"]
    no_criteria = ScriptedModels({"builder:r0:s1": say("done"), "builder:r0:s2": say("done")})
    result = BuiltinBuilder().build(
        _req(
            tmp_path,
            no_criteria,
            [],
            criteria=[],
            run_check=lambda n: {"passed": False, "items": []},
            on_refused=refused.append,
        )
    )
    assert result["status"] == "incomplete" and refused[-1] == ["criteria"]


def test_the_probe_checks_the_budget_first(tmp_path: Path) -> None:
    from app_factory.errors import CapReachedError

    class Capped(_Sink):
        """The budget runs out once the first model call is booked."""

        booked = 0

        def budget(self) -> str | None:
            return "cap:time" if self.booked else None

        def book(self, call: ModelCallRecord) -> None:
            self.booked += 1

    seen: list[str] = []
    script = ScriptedModels({"builder:r0:s1": call("write_file", {"path": "a.js", "content": "x"})})

    def run_check(name: str) -> dict[str, Any]:
        seen.append(name)
        return {"items": []}

    sink = Capped()
    with pytest.raises(CapReachedError):
        BuiltinBuilder().build(_req(tmp_path, script, [], run_check=run_check, sink=sink))
    assert sink.booked == 1 and seen == []  # stopped before the step's probe


def test_the_run_check_tool_takes_criteria_and_lists_the_failing(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>x</h1>")
    script = ScriptedModels(
        {"builder:r0:s1": call("run_check", {"name": PROBE}), "builder:r0:s2": say("done")}
    )
    run_check, _ = _table_run_check(tmp_path, [frozenset({"c01"}), frozenset({"c01", "c02"})])
    BuiltinBuilder().build(_req(tmp_path, script, [], run_check=run_check))
    from langchain_core.messages import ToolMessage

    (msg,) = [m for m in script.calls[1].messages if isinstance(m, ToolMessage)]
    total = len(CHECK_NAMES) + 2
    assert str(msg.content) == (
        f"criteria: {total - 1} of {total} pass; failing: c02 (expect 1 visible: not found)"
    )


# --- through the engine ---


@pytest.fixture
def engines() -> Iterator[list[Engine]]:
    made: list[Engine] = []
    yield made
    for e in made:
        e.close()


def test_progress_events_and_the_run_view(tmp_settings: Settings, engines: list[Engine]) -> None:
    engine = Engine(dataclasses.replace(tmp_settings, scenario="false_done"))
    engines.append(engine)
    run_id = engine.start("a shopping list")
    assert engine.view(run_id).progress is None
    engine.answer(run_id, "spec", APPROVE, "t")
    total = len(CHECK_NAMES) + 3
    events = engine.record.events_after(0, run_id)
    progress = [e.data for e in events if e.type == "build_progress"]
    assert progress == [
        {"round": 0, "step": 1, "passed": total - 1, "total": total},
        {"round": 0, "step": 2, "passed": total - 1, "total": total},
        {"round": 0, "step": 3, "passed": total, "total": total},
        {"round": 0, "step": 4, "passed": total, "total": total},
    ]
    assert engine.view(run_id).progress == {"passed": total, "total": total, "round": 0, "step": 4}
    steps = engine.record.build_steps(run_id)
    assert [(s["round"], s["attempt"], s["step"]) for s in steps] == [
        (0, 1, k) for k in range(1, 5)
    ]


def test_a_replay_writes_one_row_per_step(tmp_settings: Settings, engines: list[Engine]) -> None:
    engine = Engine(tmp_settings)
    engines.append(engine)
    engine.record.create_run("r-20261204-6a0001", "idea", Caps())
    ws = tmp_settings.data_dir / "ws"
    ws.mkdir(parents=True)
    script = ScriptedModels(
        {
            "builder:r0:s1": call("write_file", {"path": "index.html", "content": "x"}),
            "builder:r0:s2": say("done"),
        }
    )
    rows: list[dict[str, Any]] = []

    def on_step(row: dict[str, Any]) -> None:
        rows.append(row)
        engine.record.add_build_step("r-20261204-6a0001", "build", 0, 1, row)

    for _ in range(2):  # the same attempt run twice (a replay)
        BuiltinBuilder().build(_req(ws, script, [], on_step=on_step))
    assert len(rows) == 4
    assert [s["step"] for s in engine.record.build_steps("r-20261204-6a0001")] == [1, 2]
    progress = [
        e for e in engine.record.events_after(0, "r-20261204-6a0001") if e.type == "build_progress"
    ]
    assert len(progress) == 2


def test_old_runs_caps_give_the_guard_its_defaults(
    tmp_settings: Settings, engines: list[Engine]
) -> None:
    settings = dataclasses.replace(tmp_settings, scenario="stall")
    engine = Engine(settings)
    engines.append(engine)
    run_id = engine.start("a shopping list")
    old = {k: v for k, v in Caps().to_dict().items() if k not in ("stall_steps", "repeat_limit")}
    with sqlite3.connect(settings.record_path) as conn:
        conn.execute("UPDATE runs SET caps = ? WHERE id = ?", (json.dumps(old), run_id))
    assert engine.record.caps(run_id).stall_steps == 6
    view = engine.answer(run_id, "spec", APPROVE, "t")
    assert view.summary.stop_reason == "stall: 6 steps with no new criterion passing"
    assert len(engine.record.build_steps(run_id)) == 7
