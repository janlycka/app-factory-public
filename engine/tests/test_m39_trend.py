"""M39 T1: `GET /metrics` gains `trend` and `trend_weeks` ("Is the factory getting better?").

`trend`: the last 12 finished runs (delivered or stopped), oldest first, each `{run_id,
finished_at, status, tokens, minutes, fix_rounds}`. Tokens: the run's booked input+output
tokens, null when none of its calls reported any; minutes: creation to the latest
`run_finished`; fix rounds: the run's build rounds after the first (a retry keeps its round).
`trend_weeks`: the last 6 local weeks (Monday first, this week last) with the same measures as
medians. The local zone is New York, as in the M34 daily tests."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from app_factory import dashboard
from app_factory.record import open_record
from app_factory.rulebook import Rulebook
from test_m23_metrics import KEYS, NOW, Clock, Fake, _call, _run

RUN_KEYS = {"run_id", "finished_at", "status", "tokens", "minutes", "fix_rounds"}
WEEK_KEYS = {
    "week_start",
    "finished",
    "delivered",
    "delivered_rate",
    "tokens",
    "minutes",
    "fix_rounds",
}


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def eng(tmp_path: Path, clock: Clock) -> Iterator[Fake]:
    rec = open_record(tmp_path / "record.sqlite", clock=clock)
    yield Fake(rec, Rulebook.open(tmp_path / "rulebook", rec))
    rec.close()


@pytest.fixture(autouse=True)
def new_york(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _builds(eng: Fake, run_id: str, rounds: list[int]) -> None:
    for rnd in rounds:
        eng.record.stage_started(run_id, "build", rnd)


def test_empty_record_has_an_empty_trend_and_six_empty_weeks(eng: Fake) -> None:
    m = dashboard.metrics(eng, now=NOW)
    assert set(m) == KEYS | {"daily", "eur_per_usd", "trend", "trend_weeks"}
    assert m["trend"] == []
    weeks = m["trend_weeks"]
    assert len(weeks) == 6
    # NOW is Friday 11 Dec 2026, 07:00 in New York: this week began Monday 7 Dec
    assert [w["week_start"] for w in weeks] == [
        "2026-11-02",
        "2026-11-09",
        "2026-11-16",
        "2026-11-23",
        "2026-11-30",
        "2026-12-07",
    ]
    for w in weeks:
        assert set(w) == WEEK_KEYS
        assert w["finished"] == 0
        assert w["delivered_rate"] is None
        assert w["tokens"] is None
        assert w["minutes"] is None
        assert w["fix_rounds"] is None


def test_trend_is_the_last_twelve_finished_runs_oldest_first(eng: Fake, clock: Clock) -> None:
    hour = timedelta(hours=1)
    for i in range(15):
        _run(eng, clock, f"r-{i:02d}", (40 - i) * hour, 10 + i, "delivered" if i % 3 else "stopped")
    _run(eng, clock, "r-waiting", 2 * hour, 0, "waiting")
    _run(eng, clock, "r-running", hour, 0, "running")
    trend = dashboard.metrics(eng, now=NOW)["trend"]
    assert [t["run_id"] for t in trend] == [f"r-{i:02d}" for i in range(3, 15)]
    for t in trend:
        assert set(t) == RUN_KEYS
    assert trend[0]["status"] == "stopped"
    assert trend[1]["status"] == "delivered"
    assert trend[0]["minutes"] == 13.0
    assert trend[-1]["minutes"] == 24.0
    # finished_at: the run's latest `run_finished`
    assert trend[-1]["finished_at"] == (NOW - 26 * hour + timedelta(minutes=24)).isoformat()


def test_tokens_are_the_runs_booked_tokens_unknown_is_null(eng: Fake, clock: Clock) -> None:
    hour = timedelta(hours=1)
    _run(eng, clock, "r-a", 5 * hour, 10, "delivered")
    _call(eng, "r-a", 5 * hour, 0.1, tokens=(1000, 500))
    _call(eng, "r-a", 5 * hour, 0.1, tokens=(200, None))
    _call(eng, "r-a", 5 * hour, None, tokens=(None, None))  # adds nothing
    _run(eng, clock, "r-b", 4 * hour, 10, "delivered")
    _call(eng, "r-b", 4 * hour, None, tokens=(None, None))  # nothing reported: unknown
    _run(eng, clock, "r-c", 3 * hour, 10, "stopped")  # no calls: unknown
    trend = {t["run_id"]: t for t in dashboard.metrics(eng, now=NOW)["trend"]}
    assert trend["r-a"]["tokens"] == 1700
    assert trend["r-b"]["tokens"] is None
    assert trend["r-c"]["tokens"] is None


def test_fix_rounds_are_build_rounds_after_the_first(eng: Fake, clock: Clock) -> None:
    hour = timedelta(hours=1)
    _run(eng, clock, "r-none", 5 * hour, 10, "stopped")  # stopped before any build
    _run(eng, clock, "r-one", 4 * hour, 10, "delivered")
    _builds(eng, "r-one", [0, 0])  # a retry keeps its round
    _run(eng, clock, "r-three", 3 * hour, 10, "delivered")
    _builds(eng, "r-three", [0, 1, 2, 2])
    eng.record.stage_started("r-three", "checks", 5)  # other stages do not count
    trend = {t["run_id"]: t for t in dashboard.metrics(eng, now=NOW)["trend"]}
    assert trend["r-none"]["fix_rounds"] == 0
    assert trend["r-one"]["fix_rounds"] == 0
    assert trend["r-three"]["fix_rounds"] == 2


def test_weeks_hold_the_medians_of_the_runs_finished_in_them(eng: Fake, clock: Clock) -> None:
    day = timedelta(days=1)
    # This week (from Mon 7 Dec): two delivered, one stopped
    _run(eng, clock, "r-w1", 1 * day, 10, "delivered")
    _call(eng, "r-w1", 1 * day, 0.1, tokens=(1000, 0))
    _builds(eng, "r-w1", [0, 1])
    _run(eng, clock, "r-w2", 2 * day, 20, "delivered")
    _call(eng, "r-w2", 2 * day, 0.1, tokens=(3000, 0))
    _builds(eng, "r-w2", [0])
    _run(eng, clock, "r-w3", 3 * day, 60, "stopped")
    _call(eng, "r-w3", 3 * day, 0.1, tokens=(99000, 0))  # stopped: not in tokens
    _builds(eng, "r-w3", [0, 1, 2, 3])
    # Last week (30 Nov to 6 Dec): one stopped
    _run(eng, clock, "r-l1", 8 * day, 30, "stopped")
    # Seven weeks ago: outside the six weeks
    _run(eng, clock, "r-old", 50 * day, 5, "delivered")
    weeks = dashboard.metrics(eng, now=NOW)["trend_weeks"]
    this, last = weeks[-1], weeks[-2]
    assert this["finished"] == 3
    assert this["delivered"] == 2
    assert this["delivered_rate"] == pytest.approx(2 / 3)
    assert this["tokens"] == 2000  # median of the delivered runs' 1000 and 3000
    assert this["minutes"] == 20.0
    assert this["fix_rounds"] == 1  # median of 1, 0, 3
    assert last["finished"] == 1
    assert last["delivered_rate"] == 0.0
    assert last["tokens"] is None
    assert last["minutes"] == 30.0
    assert last["fix_rounds"] == 0
    assert sum(w["finished"] for w in weeks) == 4


def test_a_week_is_the_local_week_of_the_finish(eng: Fake, clock: Clock) -> None:
    # Monday 7 Dec 02:00 UTC is Sunday 6 Dec 21:00 in New York: last week
    sunday_night = NOW.replace(day=7, hour=2)
    _run(eng, clock, "r-sun", NOW - sunday_night + timedelta(minutes=10), 10, "delivered")
    weeks = dashboard.metrics(eng, now=NOW)["trend_weeks"]
    assert weeks[-2]["finished"] == 1
    assert weeks[-1]["finished"] == 0
