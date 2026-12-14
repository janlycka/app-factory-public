"""F3 (M5 review): the poll lease is renewed before each spec read, and a poll that lost it
stops (recorded error, no marker moved); auto-starts are counted against the daily cap in
the transaction that creates the run, so two pollers cannot pass the cap."""

import dataclasses
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app_factory import ideas
from app_factory.config import IdeasSettings, Settings
from app_factory.record import Record
from app_factory.runner import Engine
from ideas_fixtures import row, write_folder

WAIT = 30.0


class StealingSource(ideas.LocalIdeasSource):
    """Another poller takes the lease while the first spec file is read."""

    def __init__(self, folder: Path, record: Record) -> None:
        super().__init__(folder)
        self.record = record
        self.reads: list[str] = []
        self.steal = False

    def _spec(self, rel: str) -> str | ideas._Missing:
        self.reads.append(rel)
        if self.steal:
            later = (datetime.now(UTC) + timedelta(minutes=10)).isoformat()
            with sqlite3.connect(self.record.path) as conn:
                conn.execute(
                    "UPDATE idea_sources SET poll_owner = 'other', poll_until = ? WHERE source = ?",
                    (later, self.key),
                )
        return super()._spec(rel)


def test_a_lost_lease_stops_the_poll(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    source = StealingSource(folder, record)
    service = ideas.IdeasService(record, IdeasSettings(folder=folder), source, hooks=None)
    service.poll()
    marker = record.idea_source(source.key)["marker"]  # type: ignore[index]
    write_folder(folder, [row(1), row(2), row(3)])
    source.steal = True
    status = service.poll()
    assert source.reads == ["throwaway/gadget-002.md"]
    assert status["last_error"] == "poll lease lost"
    assert [i["idea_id"] for i in status["ideas"]] == ["idea-002"]
    after = record.idea_source(source.key)
    assert after is not None
    assert after["marker"] == marker  # the next poll reads this snapshot again
    assert after["poll_owner"] == "other"  # not released by the poll that lost it


def test_the_lease_is_renewed_before_each_spec_read(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    seen: list[str | None] = []

    class Watching(ideas.LocalIdeasSource):
        def _spec(self, rel: str) -> str | ideas._Missing:
            seen.append((record.idea_source(self.key) or {}).get("poll_until"))
            time.sleep(0.01)  # the lease is stored to the millisecond
            return super()._spec(rel)

    source = Watching(folder)
    service = ideas.IdeasService(record, IdeasSettings(folder=folder), source, hooks=None)
    service.poll()
    write_folder(folder, [row(1), row(2), row(3)])
    service.poll()
    assert len(seen) == 2 and seen[0] is not None and seen[1] is not None
    assert seen[1] > seen[0]


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def engine(tmp_settings: Settings, tmp_path: Path) -> Iterator[Engine]:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    s = dataclasses.replace(
        tmp_settings, ideas=IdeasSettings(folder=folder, autostart=True, daily_runs=2)
    )
    eng = Engine(s, ideas_clock=Clock())
    eng.ideas.poll()
    write_folder(folder, [row(1), row(2), row(3), row(4), row(5)])
    yield eng
    eng.close()


def test_two_pollers_cannot_pass_the_daily_cap(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = engine.ideas
    monkeypatch.setattr(service, "_autostart", lambda: None)
    service.poll()  # pulls four ideas, starts none
    monkeypatch.undo()
    # both pollers read the day's count before either started a run
    monkeypatch.setattr(engine.record, "auto_started_since", lambda *a, **k: 0)
    service._autostart()
    service._autostart()
    for t in engine.threads:
        t.join(timeout=WAIT)
    started = [i for i in service.status()["ideas"] if i["run_id"]]
    assert len(started) == 2
    assert len(engine.runs()) == 2
