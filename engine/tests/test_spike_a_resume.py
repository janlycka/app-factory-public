"""Spike A: a LangGraph run on SqliteSaver survives SIGKILL in the middle of a node.

Each step runs engine/spikes/a_resume/graph_spike.py as its own OS process.
Findings: docs/spikes/A-resume.md.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "spikes" / "a_resume" / "graph_spike.py"
NODES = ["shape", "approve_spec", "plan", "build", "checks", "approve_result", "deliver"]


def _env(durability: str, gate: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["SPIKE_DURABILITY"] = durability
    env["SPIKE_BUILD_GATE"] = str(gate)
    env.pop("SPIKE_BUILD_SELF_KILL", None)
    return env


def _run(args: list[str], env: dict[str, str]) -> dict[str, Any]:
    """Run one CLI step to completion; return its final JSON line (the status)."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def _wait_for_line(log: Path, line: str, proc: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if log.exists() and line in log.read_text().splitlines():
            return
        assert proc.poll() is None, "engine process ended before reaching the line"
        time.sleep(0.02)
    raise AssertionError(f"{line!r} never appeared in the log")


def _kill_during_build(
    thread: str, db: Path, log: Path, answer: str, env: dict[str, str]
) -> dict[str, Any]:
    """Answer the spec interrupt, let the run enter build, read state from a
    third process while build blocks, then SIGKILL the engine process."""
    proc = subprocess.Popen(
        [sys.executable, str(SCRIPT), "resume", thread, str(db), str(log), "--answer", answer],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        _wait_for_line(log, "start build", proc)
        # A fresh process reads the state while the engine holds the database (WAL).
        status = _run(["status", str(db), thread], env)
    finally:
        proc.send_signal(signal.SIGKILL)
        proc.wait(timeout=10)
    assert proc.returncode == -signal.SIGKILL
    return status


def _counts(log: Path) -> Counter[str]:
    return Counter(log.read_text().splitlines())


@pytest.mark.parametrize("durability", ["sync", "async"])
def test_resume_after_kill_runs_every_node_once(tmp_path: Path, durability: str) -> None:
    db, log, gate = tmp_path / "runs.sqlite", tmp_path / "exec.log", tmp_path / "gate"
    env = _env(durability, gate)
    thread = "run-1"

    first = _run(["start", thread, str(db), str(log)], env)
    assert first["next"] == ["approve_spec"]
    assert first["interrupts"][0]["value"]["question"] == "approve spec?"

    during = _kill_during_build(thread, db, log, '{"approved": true}', env)
    assert during["next"] == ["build"]
    assert during["done"] == ["shape", "approve_spec", "plan"]
    assert during["interrupts"] == []

    gate.touch()  # the rerun of build may finish
    second = _run(["resume", thread, str(db), str(log)], env)
    assert second["next"] == ["approve_result"]
    assert second["interrupts"][0]["task"] == "approve_result"

    final = _run(["resume", thread, str(db), str(log), "--answer", '"ship it"'], env)
    assert final["next"] == []
    assert final["done"] == NODES

    c = _counts(log)
    for node in NODES:
        assert c[f"end {node}"] == 1, node
    # build was killed once, then run again from its start
    assert c["start build"] == 2
    # finished before the kill: not run again
    assert c["start shape"] == 1
    assert c["start plan"] == 1
    # trap: an interrupt node runs again from its start on resume, so the code
    # before interrupt() runs twice (once to ask, once when answered)
    assert c["start approve_spec"] == 2
    assert c["ask approve_spec"] == 2
    assert c["start approve_result"] == 2
    assert c["ask approve_result"] == 2


def test_exit_durability_loses_work_since_last_interrupt(tmp_path: Path) -> None:
    """Trap: with durability="exit" a kill loses the answer and every node
    finished since the run was last resumed; they all run again."""
    db, log, gate = tmp_path / "runs.sqlite", tmp_path / "exec.log", tmp_path / "gate"
    env = _env("exit", gate)
    thread = "run-exit"

    _run(["start", thread, str(db), str(log)], env)
    during = _kill_during_build(thread, db, log, '{"approved": true}', env)
    # the reader sees nothing of the running resume: still waiting for approval
    assert during["next"] == ["approve_spec"]

    gate.touch()
    after = _run(["resume", thread, str(db), str(log)], env)
    # the approval was lost: the run asks again
    assert after["next"] == ["approve_spec"]
    c = _counts(log)
    assert c["end plan"] == 1
    assert c["end approve_spec"] == 1
    assert c["ask approve_spec"] == 3
