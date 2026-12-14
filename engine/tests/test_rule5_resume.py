"""C6, hard rule 5: a resumed run never repeats a finished, paid step.

Real subprocesses, scenario `slow-build` (the builder blocks until `<data>/gate-build-r<n>`
exists). The run is killed (SIGKILL) in round-0 build, resumed from a new process without
asking for the spec again, killed again in round-1 build (after the paid round-0 review),
resumed again and finished. Under `off_rule5` (durability `exit`) the approval is asked
again and paid steps repeat, so this test goes red.
"""

import subprocess
import time
from collections import Counter
from pathlib import Path

from app_factory.record import open_record
from proc import kill, run_factory, start_factory

SLOW = {"FACTORY_SCENARIO": "slow-build"}


def _wait_for_build(data: Path, round: int, proc: subprocess.Popen[str]) -> str:
    """Wait until the run's build of `round` has started; return the run id."""
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        assert proc.poll() is None, "the engine process ended before the build"
        if (data / "factory.sqlite").exists():
            rec = open_record(data / "factory.sqlite")
            try:
                for e in rec.events_after(0):
                    started = e.type == "stage_started" and e.stage == "build"
                    if started and e.data["round"] == round:
                        return e.run_id
            finally:
                rec.close()
        time.sleep(0.05)
    raise AssertionError(f"build round {round} never started")


def test_kills_in_two_builds_repeat_no_finished_paid_step(tmp_path: Path) -> None:
    data = tmp_path / "data"

    # 1. run with auto-approve; killed in round-0 build
    proc = start_factory(["run", "a todo app", "--auto-approve"], data, SLOW)
    try:
        run_id = _wait_for_build(data, 0, proc)
    finally:
        kill(proc)

    # 2. resume from a new process: round-0 build reruns; killed in round-1 build
    (data / "gate-build-r0").touch()
    proc = start_factory(["resume", run_id], data, SLOW)
    try:
        assert _wait_for_build(data, 1, proc) == run_id
    finally:
        kill(proc)

    # 3. resume again: round-1 build, checks, review, then the result approval
    (data / "gate-build-r1").touch()
    resumed = run_factory(["resume", run_id], data, SLOW)
    assert resumed.returncode == 0, resumed.stderr
    assert "waiting for result approval" in resumed.stdout
    done = run_factory(["answer", run_id, "result", "--accept"], data, SLOW)
    assert done.returncode == 0, done.stderr
    assert "status delivered" in done.stdout

    rec = open_record(data / "factory.sqlite")
    try:
        rows = rec.stages(run_id)
        events = rec.events_after(0, run_id)
    finally:
        rec.close()

    outcomes = Counter((r.stage, r.round, r.outcome) for r in rows)
    for stage, rnd in {(r.stage, r.round) for r in rows}:
        assert outcomes[(stage, rnd, "ok")] == 1, (stage, rnd)
    assert outcomes[("build", 0, "killed")] == 1
    assert outcomes[("build", 1, "killed")] == 1
    assert len(rows) == 15  # 13 stages (layouts since M8) + 2 killed builds

    calls = Counter(e.data["role"] for e in events if e.type == "model_call")
    assert calls["reviewer:r0"] == 1
    assert calls["shape"] == 1
    assert calls["layouts"] == 1
    approvals = [e.data["kind"] for e in events if e.type == "approval_given"]
    assert approvals == ["spec", "result"]
    waits = [e.data["kind"] for e in events if e.type == "waiting_for_approval"]
    assert waits == ["spec", "result"]
    assert [e.type for e in events if e.type == "run_resumed"] == ["run_resumed"] * 2
