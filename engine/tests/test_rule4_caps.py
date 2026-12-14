"""C7, hard rule 4: caps on steps, time, cost and retries. Each run stops cleanly: status
`stopped`, the reason in the record and the state, `run_stopped` and `run_finished`
events, and the checkpoint readable afterwards. Switch-off: `off_rule4` (every test here
goes red)."""

import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

import pytest
from langchain_core.messages import HumanMessage

from app_factory import models, scenarios
from app_factory.builder import BuiltinBuilder
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.plugs import Builder, BuildRequest, ScriptedBuilder
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, calls, say


@dataclass
class SlowBuilder:
    """Builds as the scripted builder does (its one model call first), then sleeps: the
    time cap is then reached at the next stage's entry, not inside the build."""

    seconds: float

    def build(self, req: BuildRequest) -> dict[str, Any]:
        result = ScriptedBuilder().build(req)
        time.sleep(self.seconds)
        return result


@dataclass
class LoopingBuilder:
    """Makes model calls until the budget check stops it (at most `max_builder_calls`)."""

    def build(self, req: BuildRequest) -> dict[str, Any]:
        for _ in range(req.max_builder_calls):
            models.invoke_model(
                req.models("builder:r0", "builder"),
                [HumanMessage("build")],
                seconds=10,
                what="builder",
                role="builder:r0",
                sink=req.sink,
            )
        return {"status": "limit", "summary": "", "assumptions": [], "files": []}


@dataclass
class SleepyLoopingBuilder:
    """Sleeps before each model call, so the stage's own time grows while it runs."""

    seconds: float

    def build(self, req: BuildRequest) -> dict[str, Any]:
        for _ in range(req.max_builder_calls):
            time.sleep(self.seconds)
            models.invoke_model(
                req.models("builder:r0", "builder"),
                [HumanMessage("build")],
                seconds=10,
                what="builder",
                role="builder:r0",
                sink=req.sink,
            )
        return {"status": "limit", "summary": "", "assumptions": [], "files": []}


@pytest.fixture
def engines(tmp_settings: Settings) -> Iterator[list[Engine]]:
    made: list[Engine] = []
    yield made
    for e in made:
        e.close()


def _engine(
    engines: list[Engine],
    settings: Settings,
    caps: Caps,
    scenario: str = "happy",
    builder: Builder | None = None,
) -> Engine:
    settings = replace(settings, caps=caps, scenario=scenario)
    sc = scenarios.load(scenario, settings.data_dir)
    if builder is not None:
        sc.plugs.builder = builder
    engine = Engine(settings, plugs=sc.plugs, models=sc.models)
    engines.append(engine)
    return engine


def _run_past_spec(engine: Engine) -> str:
    run_id = engine.start("a todo app")
    assert engine.view(run_id).waiting_for == "spec"
    engine.answer(run_id, "spec", {"decision": "approve"}, "test")
    return run_id


def _assert_stopped_cleanly(engine: Engine, run_id: str, reason: str) -> None:
    summary = engine.record.run(run_id)
    assert summary is not None
    assert (summary.status, summary.stop_reason) == ("stopped", reason)
    snap = engine.state(run_id)  # the checkpoint is readable
    assert snap.next == ()
    assert snap.values["stop_reason"] == reason
    events = engine.record.events_after(0, run_id)
    assert [e.type for e in events[-2:]] == ["run_stopped", "run_finished"]
    assert events[-2].data == {"reason": reason}
    assert events[-1].data == {"outcome": "stopped"}
    assert engine.view(run_id).summary.stop_reason == reason


def test_step_cap_stops_the_run(tmp_settings: Settings, engines: list[Engine]) -> None:
    engine = _engine(engines, tmp_settings, Caps(max_steps=5))
    run_id = _run_past_spec(engine)
    _assert_stopped_cleanly(engine, run_id, "cap:steps")
    rows = engine.record.stages(run_id)
    # M8: the layouts stage is one more row before the approval
    assert [r.stage for r in rows] == [
        "intake",
        "shape",
        "layouts",
        "approve_spec",
        "plan",
        "build",
    ]
    assert rows[-1].outcome == "capped"


def test_time_cap_stops_the_run(tmp_settings: Settings, engines: list[Engine]) -> None:
    # The stages before build must fit under the cap even on a loaded machine (0.2 s did
    # not, once, with three test suites running); the build alone must pass it.
    engine = _engine(engines, tmp_settings, Caps(max_seconds=1.5), builder=SlowBuilder(1.8))
    run_id = _run_past_spec(engine)
    _assert_stopped_cleanly(engine, run_id, "cap:time")
    rows = engine.record.stages(run_id)
    assert (rows[-2].stage, rows[-2].outcome) == ("build", "ok")
    assert (rows[-1].stage, rows[-1].outcome) == ("checks", "capped")


def test_time_cap_stops_inside_a_stage(tmp_settings: Settings, engines: list[Engine]) -> None:
    # The budget check before each model call counts the running stage's own time: ten
    # calls 0.15 s apart under a 0.5 s cap stop after about three, not after the stage
    # ends (the probe that found this: all ten calls passed).
    caps = Caps(max_seconds=0.5, max_builder_calls=10)
    engine = _engine(engines, tmp_settings, caps, builder=SleepyLoopingBuilder(0.15))
    run_id = _run_past_spec(engine)
    _assert_stopped_cleanly(engine, run_id, "cap:time")
    build = [r for r in engine.record.stages(run_id) if r.stage == "build"]
    assert [(r.outcome, r.error) for r in build] == [("capped", "CapReachedError")]
    events = engine.record.events_after(0, run_id)
    calls = [e for e in events if e.type == "model_call" and e.stage == "build"]
    assert 1 <= len(calls) <= 5


def test_cost_cap_stops_inside_a_stage(tmp_settings: Settings, engines: list[Engine]) -> None:
    # Unknown-cost replies count 0.50 USD each against the 2.00 USD cap: shape, overview
    # (M22) and layouts (M8) and one builder call reach it; the budget check stops the
    # second builder call.
    engine = _engine(engines, tmp_settings, Caps(), "unknown-cost", LoopingBuilder())
    run_id = _run_past_spec(engine)
    _assert_stopped_cleanly(engine, run_id, "cap:cost")
    usage = engine.record.usage(run_id)
    assert (usage.cost_known_usd, usage.unknown_calls) == (0.0, 4)
    build = [r for r in engine.record.stages(run_id) if r.stage == "build"]
    assert [(r.outcome, r.error, r.unknown_calls) for r in build] == [
        ("capped", "CapReachedError", 1)
    ]


def test_retry_cap_stops_the_run(tmp_settings: Settings, engines: list[Engine]) -> None:
    engine = _engine(engines, tmp_settings, Caps(), "always-fail-build")
    run_id = _run_past_spec(engine)
    _assert_stopped_cleanly(engine, run_id, "cap:retries")
    build = [(r.attempt, r.outcome) for r in engine.record.stages(run_id) if r.stage == "build"]
    assert build == [(1, "failed"), (2, "failed"), (3, "failed"), (4, "capped")]


@dataclass
class CheckingBuilder:
    """The built-in builder whose one step asks for eight checks, each taking
    `seconds`: the budget check before each check stops it (M2 fix 1, finding 2)."""

    seconds: float
    ran: list[str]

    def build(self, req: BuildRequest) -> dict[str, Any]:
        def run_check(name: str) -> dict[str, Any]:
            self.ran.append(name)
            time.sleep(self.seconds)
            return {"passed": True, "detail": "ok"}

        return BuiltinBuilder().build(replace(req, run_check=run_check))


def test_time_cap_stops_between_checks(tmp_settings: Settings, engines: list[Engine]) -> None:
    replies = scenarios._happy_replies()
    replies["builder:r0:s1"] = calls(*[("run_check", {"name": "page-opens"})] * 8)
    replies["builder:r0:s2"] = say("done")
    ran: list[str] = []
    settings = replace(tmp_settings, caps=Caps(max_seconds=0.5))
    sc = scenarios.load("happy", settings.data_dir)
    sc.plugs.builder = CheckingBuilder(0.15, ran)
    engine = Engine(settings, plugs=sc.plugs, models=ScriptedModels(replies))
    engines.append(engine)
    run_id = _run_past_spec(engine)
    _assert_stopped_cleanly(engine, run_id, "cap:time")
    build = [r for r in engine.record.stages(run_id) if r.stage == "build"]
    assert [(r.outcome, r.error) for r in build] == [("capped", "CapReachedError")]
    assert 1 <= len(ran) <= 5
