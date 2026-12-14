"""G6, hard rule 11: a build that loops or stalls is stopped (ADR-009 section 5).

Each guard scenario runs through `Engine` and the graph (shape, spec approval, plan,
build) with `BuiltinBuilder`, the scripted model and a `TableChecker`. The guard stops the
run: status `stopped`, the fixed reason in `summary.stop_reason`, a `guard_stop` event,
the builder's calls booked, one build attempt (not retried), the checkpoint saved, and a
resume refused (a stopped run has finished).

Switch-off: `off_rule11_guard` (`guard.check` never stops): every test here goes red.
"""

import dataclasses
import sqlite3
from collections.abc import Iterator

import pytest

from app_factory import scenarios
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.errors import RunNotWaitingError
from app_factory.runner import Engine

# scenario -> (kind, fixed reason, detail, the step the guard stops at)
CASES = {
    "loop_file": (
        "loop:file",
        "loop: a file went back to an earlier state twice",
        "index.html",
        4,
    ),
    "loop_call": ("loop:call", "loop: the same tool call 3 times", "read_file", 4),
    "loop_check": (
        "loop:check",
        "loop: the same check failed 3 times with the same error",
        "page-opens",
        4,
    ),
    "stall": ("stall", "stall: 6 steps with no new criterion passing", None, 7),
}


@pytest.fixture
def engines() -> Iterator[list[Engine]]:
    made: list[Engine] = []
    yield made
    for e in made:
        e.close()


@pytest.mark.parametrize("scenario", sorted(CASES))
def test_the_guard_stops_the_run(
    scenario: str, tmp_settings: Settings, engines: list[Engine]
) -> None:
    kind, reason, detail, stop_step = CASES[scenario]
    settings = dataclasses.replace(tmp_settings, scenario=scenario)
    engine = Engine(settings)
    engines.append(engine)
    run_id = engine.start("a shopping list")
    view = engine.answer(
        run_id, "spec", {"decision": "approve", "criteria": list(scenarios.GUARD_CRITERIA)}, "t"
    )

    # stopped with the fixed reason, shown in the summary and saved in the checkpoint
    assert (view.summary.status, view.summary.stop_reason) == ("stopped", reason)
    snap = engine.state(run_id)
    assert snap.next == ()
    assert snap.values["stop_reason"] == reason
    assert not snap.values.get("builds")  # the build never finished

    events = engine.record.events_after(0, run_id)
    (stop,) = [e for e in events if e.type == "guard_stop"]
    assert stop.data["kind"] == kind and stop.stage == "build"
    if detail is not None:
        assert stop.data["detail"] == detail
    assert [e.type for e in events[-2:]] == ["run_stopped", "run_finished"]

    # one build attempt, not retried; no checks stage after it
    stages = [(r.stage, r.outcome, r.error) for r in engine.record.stages(run_id)]
    assert [s for s in stages if s[0] == "build"] == [("build", "failed", "GuardStopError")]
    assert stages[-1][0] == "build"

    # every builder call made is booked, and the guard stopped at its step
    with sqlite3.connect(settings.record_path) as conn:
        roles = [
            r[0]
            for r in conn.execute(
                "SELECT role FROM model_calls WHERE run_id = ? AND stage = 'build'", (run_id,)
            )
        ]
    assert roles == [f"builder:r0:s{k}" for k in range(1, stop_step + 1)]
    steps = engine.record.build_steps(run_id)
    assert [s["step"] for s in steps] == list(range(1, stop_step + 1))
    assert [s["guard"] for s in steps] == [None] * (stop_step - 1) + [kind]

    # a stopped run is final: resume is refused
    with pytest.raises(RunNotWaitingError):
        engine.resume(run_id)


def test_the_guard_reads_the_run_caps(tmp_settings: Settings, engines: list[Engine]) -> None:
    """`stall_steps` from the run's caps reaches the builder: 3 stops at step 4."""
    settings = dataclasses.replace(
        tmp_settings, scenario="stall", caps=Caps(stall_steps=3, repeat_limit=3)
    )
    engine = Engine(settings)
    engines.append(engine)
    run_id = engine.start("a shopping list")
    view = engine.answer(
        run_id, "spec", {"decision": "approve", "criteria": list(scenarios.GUARD_CRITERIA)}, "t"
    )
    assert view.summary.stop_reason == "stall: 3 steps with no new criterion passing"
    assert [s["guard"] for s in engine.record.build_steps(run_id)][-1] == "stall"
    assert len(engine.record.build_steps(run_id)) == 4
