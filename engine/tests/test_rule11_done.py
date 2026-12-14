"""G7, hard rule 11: the builder's "finished" is never taken on its word (ADR-009 section 6).

A reply without tool calls is a done claim; the builder runs the probe and refuses the
claim while an item fails (a `done_refused` event, a data block naming each failing item,
`false_done` in the step's row). The second refused claim ends the attempt `incomplete`,
and the checks stage's failure starts a fix round.

Switch-off: `off_rule11_done` (`builder.done_check` says every item passes without the
probe): every test here goes red.
"""

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import HumanMessage

from app_factory import scenarios
from app_factory.builder import BuiltinBuilder
from app_factory.config import Settings
from app_factory.plugs import BuildRequest
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, call, say
from app_factory.types import ModelCallRecord

APPROVE = {"decision": "approve", "criteria": list(scenarios.GUARD_CRITERIA)}
C03_SAYS = "No error is shown"


@pytest.fixture
def engines() -> Iterator[list[Engine]]:
    made: list[Engine] = []
    yield made
    for e in made:
        e.close()


def _run(tmp_settings: Settings, engines: list[Engine], scenario: str) -> tuple[Engine, str]:
    engine = Engine(dataclasses.replace(tmp_settings, scenario=scenario))
    engines.append(engine)
    run_id = engine.start("a shopping list")
    engine.answer(run_id, "spec", APPROVE, "t")
    return engine, run_id


def _humans(engine: Engine, role: str) -> list[str]:
    assert isinstance(engine.models, ScriptedModels)
    (made,) = engine.models.calls_for(role)
    return [str(m.content) for m in made.messages if isinstance(m, HumanMessage)]


def test_false_done_is_refused_once_then_finishes(
    tmp_settings: Settings, engines: list[Engine]
) -> None:
    engine, run_id = _run(tmp_settings, engines, "false_done")
    view = engine.view(run_id)
    assert view.waiting_for == "result"
    values = engine.state(run_id).values
    (build,) = values["builds"]
    assert build["status"] == "done"

    refused = [e for e in engine.record.events_after(0, run_id) if e.type == "done_refused"]
    assert [e.data for e in refused] == [{"failing": ["c03"]}]

    # the claim's answer names c03 with its `says` and detail, inside a data block
    *_, answer = _humans(engine, "builder:r0:s3")
    assert answer.startswith("Not done: these checks fail")
    block = answer[answer.index("<failing checks>") : answer.index("</failing checks>")]
    assert "c03" in block and C03_SAYS in block and "expect 1 visible: not found" in block
    assert "c01" not in block

    rows = engine.record.build_steps(run_id)
    assert [r["false_done"] for r in rows] == [0, 1, 0, 0]
    assert [r["probed"] for r in rows] == [1, 1, 1, 1]

    done = engine.answer(run_id, "result", {"decision": "accept"}, "t")
    assert done.summary.status == "delivered"


def test_false_done_twice_ends_incomplete_and_goes_to_a_fix_round(
    tmp_settings: Settings, engines: list[Engine]
) -> None:
    engine, run_id = _run(tmp_settings, engines, "false_done_twice")
    values = engine.state(run_id).values
    builds = values["builds"]
    assert [(b["round"], b["status"]) for b in builds] == [(0, "incomplete"), (1, "done")]
    checks = values["checks"]
    assert [c["passed"] for c in checks] == [False, True]

    refused = [e for e in engine.record.events_after(0, run_id) if e.type == "done_refused"]
    assert [e.data for e in refused] == [{"failing": ["c03"]}] * 2
    rows = [r for r in engine.record.build_steps(run_id) if r["round"] == 0]
    assert [r["false_done"] for r in rows] == [0, 1, 1]

    # round 1's first message names the failing criterion in its data block
    first = _humans(engine, "builder:r1:s1")[0]
    block = first[first.index("<failing checks>") : first.index("</failing checks>")]
    assert "c03" in block and C03_SAYS in block
    assert engine.view(run_id).waiting_for == "result"


class _Sink:
    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        pass


def test_a_probe_that_cannot_run_refuses_the_claim(tmp_path: Path) -> None:
    """A broken checker never lets a done claim through."""

    def broken(name: str) -> dict[str, Any]:
        raise RuntimeError("browser gone")

    refused: list[list[str]] = []
    script = ScriptedModels(
        {
            "builder:r0:s1": call("write_file", {"path": "index.html", "content": "<h1>x</h1>"}),
            "builder:r0:s2": say("done"),
            "builder:r0:s3": say("done"),
        }
    )
    result = BuiltinBuilder().build(
        BuildRequest(
            run_id="r-20261204-0a0b0c",
            workspace=tmp_path,
            spec={},
            standards=[],
            findings=[],
            round=0,
            max_builder_calls=5,
            models=script,
            sink=_Sink(),
            run_check=broken,
            on_refused=refused.append,
        )
    )
    assert result["status"] == "incomplete"
    assert refused == [["criteria"], ["criteria"]]
    assert "browser gone" not in str(script.calls[2].messages[-1].content)
