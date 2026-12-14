"""P4 (ADR-007 sections 3, 4): an idea never gets two runs. Start twice is refused;
auto-start on repeated polls starts one run; two polls at once (two processes) meet the
lease, one is `busy`; a run row without a checkpoint (the process died between the row and
the first step) is started from its first input on the next poll or at server start.
Auto-start stops at the daily cap."""

import dataclasses
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.config import IdeasSettings, Settings
from app_factory.errors import IdeaNotStartableError, PollBusyError
from app_factory.runner import Engine
from ideas_fixtures import row, write_folder
from proc import run_factory

WAIT = 30.0


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    f = tmp_path / "ideas"
    write_folder(f, [row(1)])
    return f


def _engine(
    settings: Settings, folder: Path, clock: Clock | None = None, **ideas_kw: Any
) -> Engine:
    s = dataclasses.replace(settings, ideas=IdeasSettings(folder=folder, **ideas_kw))
    return Engine(s, ideas_clock=clock or Clock())


@pytest.fixture
def engine(tmp_settings: Settings, folder: Path) -> Iterator[Engine]:
    eng = _engine(tmp_settings, folder)
    yield eng
    eng.close()


def _join(engine: Engine) -> None:
    for t in engine.threads:
        t.join(timeout=WAIT)


def _run_ids(engine: Engine) -> list[str]:
    return [r.run_id for r in engine.runs()]


def test_start_twice_is_refused(engine: Engine, folder: Path) -> None:
    engine.ideas.poll()
    write_folder(folder, [row(1), row(2)])
    engine.ideas.poll()
    run_id = engine.ideas.start("idea-002")
    with pytest.raises(IdeaNotStartableError):
        engine.ideas.start("idea-002")
    _join(engine)
    with pytest.raises(IdeaNotStartableError):
        engine.ideas.start("idea-002")
    assert _run_ids(engine) == [run_id]


def test_a_skipped_idea_cannot_be_started(engine: Engine, folder: Path) -> None:
    engine.ideas.poll()
    write_folder(folder, [row(1), row(2, status="done")])
    engine.ideas.poll()
    with pytest.raises(IdeaNotStartableError):
        engine.ideas.start("idea-002")


def test_autostart_on_repeated_polls_starts_one_run(tmp_settings: Settings, folder: Path) -> None:
    engine = _engine(tmp_settings, folder, autostart=True)
    try:
        engine.ideas.poll()
        write_folder(folder, [row(1), row(2)])
        for _ in range(3):
            engine.ideas.poll()
        _join(engine)
        assert len(_run_ids(engine)) == 1
        (item,) = engine.ideas.status()["ideas"]
        assert item["run_id"] == _run_ids(engine)[0]
    finally:
        engine.close()


def test_autostart_stops_at_the_daily_cap(tmp_settings: Settings, folder: Path) -> None:
    clock = Clock()
    engine = _engine(tmp_settings, folder, clock, autostart=True, daily_runs=2)
    try:
        engine.ideas.poll()
        write_folder(folder, [row(1), row(2), row(3), row(4)])
        engine.ideas.poll()
        engine.ideas.poll()
        _join(engine)
        states = {i["idea_id"]: i["run_id"] for i in engine.ideas.status()["ideas"]}
        assert sum(1 for r in states.values() if r) == 2
        assert states["idea-004"] is None
        # a person may still start it
        engine.ideas.start("idea-004")
        _join(engine)
        clock.now += timedelta(days=1)
        engine.ideas.poll()
        _join(engine)
        states = {i["idea_id"]: i["run_id"] for i in engine.ideas.status()["ideas"]}
        assert all(states.values())
    finally:
        engine.close()


def test_two_polls_at_once_meet_the_lease(
    engine: Engine, tmp_settings: Settings, folder: Path
) -> None:
    key = engine.ideas.source.key  # type: ignore[union-attr]
    now = datetime.now(UTC)
    assert engine.record.take_poll_lease(key, "other-process", now, now + timedelta(minutes=5))
    with pytest.raises(PollBusyError):
        engine.ideas.poll()
    done = run_factory(["ideas", "poll"], tmp_settings.data_dir, {"FACTORY_IDEAS_DIR": str(folder)})
    assert done.returncode == 3, done.stderr
    assert "busy" in done.stderr
    engine.record.release_poll_lease(key, "other-process")
    engine.ideas.poll()  # free again


def test_an_expired_lease_is_taken_over(engine: Engine) -> None:
    key = engine.ideas.source.key  # type: ignore[union-attr]
    long_ago = datetime(2020, 1, 1, tzinfo=UTC)
    assert engine.record.take_poll_lease(key, "dead", long_ago, long_ago + timedelta(minutes=5))
    engine.ideas.poll()


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def _kill_between_row_and_first_step(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> str:
    """Start an idea whose process "dies" right after the run row is written."""
    monkeypatch.setattr(engine, "_launch", lambda *a, **k: None)
    engine.ideas.start("idea-002")
    monkeypatch.undo()
    (summary,) = engine.runs()
    # the claim stays as the dead process left it: owned by a pid that is gone
    with sqlite3.connect(engine.record.path) as conn:
        conn.execute(
            "UPDATE runs SET owner_pid = ?, owner_started = 1, owner_thread = 1 WHERE id = ?",
            (_dead_pid(), summary.run_id),
        )
    assert engine.state(summary.run_id).created_at is None  # no checkpoint
    return summary.run_id


def test_a_run_without_a_checkpoint_is_started_on_the_next_poll(
    engine: Engine, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine.ideas.poll()
    write_folder(folder, [row(1), row(2)])
    engine.ideas.poll()
    run_id = _kill_between_row_and_first_step(engine, monkeypatch)
    engine.ideas.poll()
    _join(engine)
    view = engine.view(run_id)
    assert view.waiting_for == "spec"
    assert _run_ids(engine) == [run_id]
    started = [e for e in engine.record.events_after(0, run_id) if e.type == "run_started"]
    assert len(started) == 1
    engine.ideas.poll()  # it has a checkpoint now: not started again
    _join(engine)
    assert [s.stage for s in engine.view(run_id).stages].count("intake") == 1


def test_a_run_without_a_checkpoint_is_started_at_server_start(
    tmp_settings: Settings, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = _engine(tmp_settings, folder)
    try:
        engine.ideas.poll()
        write_folder(folder, [row(1), row(2)])
        engine.ideas.poll()
        run_id = _kill_between_row_and_first_step(engine, monkeypatch)
    finally:
        engine.close()
    engine = _engine(tmp_settings, folder)
    try:
        app = api.create_app(
            engine,
            engine.record,
            "t" * 40,
            graph.graph_description(),
            ideas=engine.ideas,
            ideas_interval=3600,
        )
        with TestClient(app):
            pass
        _join(engine)
        assert engine.view(run_id).waiting_for == "spec"
    finally:
        engine.close()


def test_a_run_owned_by_a_live_process_is_left_alone(
    engine: Engine, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine.ideas.poll()
    write_folder(folder, [row(1), row(2)])
    engine.ideas.poll()
    monkeypatch.setattr(engine, "_launch", lambda *a, **k: None)
    engine.ideas.start("idea-002")  # row written, still claimed by this thread
    monkeypatch.undo()
    (summary,) = engine.runs()
    # another live owner (this process, another thread id) holds it
    with sqlite3.connect(engine.record.path) as conn:
        conn.execute("UPDATE runs SET owner_thread = -1 WHERE id = ?", (summary.run_id,))
    engine.ideas.poll()
    _join(engine)
    assert engine.state(summary.run_id).created_at is None
