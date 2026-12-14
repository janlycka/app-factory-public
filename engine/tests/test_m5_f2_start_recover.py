"""F2 (M5 review): Start racing a poll's recovery. Recovery skips runs this process owns, so
Start and a recovery at the same time leave exactly one running run, which reaches the spec
approval; a launch that fails after the run row releases the claim, so a later poll
recovers the run; a run whose owner process is dead is recovered without anyone releasing
its claim by hand."""

import dataclasses
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory.config import IdeasSettings, Settings
from app_factory.runner import Engine
from ideas_fixtures import row, write_folder

WAIT = 30.0


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    f = tmp_path / "ideas"
    write_folder(f, [row(1)])
    return f


@pytest.fixture
def engine(tmp_settings: Settings, folder: Path) -> Iterator[Engine]:
    eng = Engine(dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder)))
    eng.ideas.poll()
    write_folder(folder, [row(1), row(2)])
    eng.ideas.poll()
    yield eng
    eng.close()


def _join(engine: Engine) -> None:
    for t in engine.threads:
        t.join(timeout=WAIT)


def _in_thread(fn: Any) -> Any:
    out: list[Any] = []
    t = threading.Thread(target=lambda: out.append(fn()), daemon=True)
    t.start()
    t.join(WAIT)
    assert out, "thread did not finish"
    return out[0]


def test_start_and_recover_at_once_make_one_run(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    row_written = threading.Event()
    recovered = threading.Event()
    real_launch = engine._launch
    timings: dict[str, float] = {}
    found: list[list[str]] = []

    def slow_launch(*args: Any, **kwargs: Any) -> None:
        row_written.set()
        recovered.wait(WAIT)
        real_launch(*args, **kwargs)

    monkeypatch.setattr(engine, "_launch", slow_launch)

    def recover() -> list[str]:
        row_written.wait(WAIT)
        began = time.monotonic()
        try:
            return engine.ideas.recover()
        finally:
            timings["recover"] = time.monotonic() - began
            recovered.set()

    poller = threading.Thread(target=lambda: found.append(recover()), daemon=True)
    poller.start()
    run_id = engine.ideas.start("idea-002")
    poller.join(WAIT)
    _join(engine)
    assert found == [[]]
    assert timings["recover"] < 1.0  # skipped at once, not after waiting for the claim
    (summary,) = engine.runs()
    assert summary.run_id == run_id
    view = engine.view(run_id)
    assert view.waiting_for == "spec"
    assert [s.stage for s in view.stages].count("intake") == 1


def test_a_failed_launch_releases_the_claim_and_a_poll_recovers_it(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("launch failed")

    monkeypatch.setattr(engine, "_launch", broken)
    with pytest.raises(RuntimeError):
        engine.ideas.start("idea-002")
    monkeypatch.undo()
    (summary,) = engine.runs()
    with sqlite3.connect(engine.record.path) as conn:
        (owner,) = conn.execute(
            "SELECT owner_pid FROM runs WHERE id = ?", (summary.run_id,)
        ).fetchone()
    assert owner is None
    _in_thread(engine.ideas.poll)  # another thread, as the server's poller is
    _join(engine)
    assert engine.view(summary.run_id).waiting_for == "spec"


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def test_a_run_owned_by_a_dead_process_is_recovered(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine, "_launch", lambda *a, **k: None)
    engine.ideas.start("idea-002")  # the row is written, then the process "dies"
    monkeypatch.undo()
    (summary,) = engine.runs()
    with sqlite3.connect(engine.record.path) as conn:
        conn.execute(
            "UPDATE runs SET owner_pid = ?, owner_started = 1, owner_thread = 1 WHERE id = ?",
            (_dead_pid(), summary.run_id),
        )
    assert engine.ideas.recover() == [summary.run_id]
    _join(engine)
    assert engine.view(summary.run_id).waiting_for == "spec"
