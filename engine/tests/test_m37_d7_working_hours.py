"""M37 D7 (Jan): `GET /metrics` gains `working_hours_total` and `working_hours_7d`, how many
hours the factory has worked: the sum of every run's wall-clock span, from its creation to
its end. The end is its latest `run_finished` event; a run still `running` counts to now;
any other run without a finish (waiting for a person, interrupted, stopped by a crash)
counts to its latest event. The record keeps no working spans inside a run, so time
waiting for a person between start and end counts. The week clips each span to the
7 days back from now (the window of the other week metrics)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app_factory import dashboard
from app_factory.caps import Caps
from app_factory.record import Record, open_record
from app_factory.rulebook import Rulebook

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


class Clock:
    def __init__(self) -> None:
        self.at = NOW

    def __call__(self) -> datetime:
        return self.at


@dataclass
class Fake:
    record: Record
    rulebook: Rulebook


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def eng(tmp_path: Path, clock: Clock) -> Iterator[Fake]:
    rec = open_record(tmp_path / "record.sqlite", clock=clock)
    yield Fake(rec, Rulebook.open(tmp_path / "rulebook", rec))
    rec.close()


def _run(
    eng: Fake, clock: Clock, run_id: str, start: timedelta, length: timedelta, status: str
) -> None:
    """A run created `start` before NOW that ran `length`, then took `status`."""
    clock.at = NOW - start
    eng.record.create_run(run_id, "a todo app", Caps())
    clock.at = NOW - start + length
    if status == "running":
        eng.record.append_event(run_id, "stage_started", "build", {"round": 0, "attempt": 0})
    else:
        eng.record.set_status(run_id, status)  # type: ignore[arg-type]
        kind = "run_finished" if status in ("delivered", "stopped") else "stage_finished"
        eng.record.append_event(run_id, kind, None, {"status": status})
    clock.at = NOW


def test_no_runs_no_hours(eng: Fake) -> None:
    m = dashboard.metrics(eng, now=NOW)
    assert m["working_hours_total"] == 0
    assert m["working_hours_7d"] == 0


def test_hours_of_every_run_all_time_and_this_week(eng: Fake, clock: Clock) -> None:
    _run(eng, clock, "r-20261001-aaaaaa", 60 * DAY, 2 * HOUR, "delivered")  # long ago
    _run(eng, clock, "r-20261206-bbbbbb", 7 * DAY + HOUR, 3 * HOUR, "stopped")  # 2 h in the week
    _run(eng, clock, "r-20261212-cccccc", DAY, HOUR / 2, "waiting")  # to its latest event
    _run(eng, clock, "r-20261213-dddddd", 2 * HOUR, HOUR, "running")  # to now: 2 h
    m = dashboard.metrics(eng, now=NOW)
    assert m["working_hours_total"] == pytest.approx(2 + 3 + 0.5 + 2)
    assert m["working_hours_7d"] == pytest.approx(2 + 0.5 + 2)


def test_a_finished_run_counts_to_its_finish(eng: Fake, clock: Clock) -> None:
    _run(eng, clock, "r-20261213-aaaaaa", 5 * HOUR, 90 * timedelta(minutes=1), "delivered")
    # Something after its finish (a later look at it) does not stretch it.
    clock.at = NOW - HOUR
    eng.record.append_event("r-20261213-aaaaaa", "stage_started", "learn", {})
    clock.at = NOW
    m = dashboard.metrics(eng, now=NOW)
    assert m["working_hours_total"] == pytest.approx(1.5)
    assert m["working_hours_7d"] == pytest.approx(1.5)
