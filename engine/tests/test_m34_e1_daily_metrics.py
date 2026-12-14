"""M34 E1 (ADR-031): `GET /metrics` gains `daily`, 14 local days, oldest first, today last.

Runs by `created_at`'s local day, calls by `at`'s local day; the known cost summed, an
unknown cost counted in `unknown_cost_calls` and never as 0; the median minutes of the
day's finished runs, or null. The old fields stay. The local zone is set to New York so a
UTC evening falls on the day before."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from app_factory import dashboard
from app_factory.record import open_record
from app_factory.rulebook import Rulebook
from test_m23_metrics import KEYS, NOW, Clock, Fake, _call, _run

DAILY_KEYS = {
    "day",
    "runs",
    "delivered",
    "stopped",
    "cost_usd",
    "unknown_cost_calls",
    "model_calls",
    "local_calls",
    "tokens",
    "median_run_minutes",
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


def _by_day(m: dict[str, object]) -> dict[str, dict[str, object]]:
    daily = m["daily"]
    assert isinstance(daily, list)
    return {d["day"]: d for d in daily}  # type: ignore[index]


def test_daily_has_fourteen_local_days_oldest_first(eng: Fake) -> None:
    m = dashboard.metrics(eng, now=NOW)
    assert set(m) == KEYS | {"daily", "eur_per_usd", "trend", "trend_weeks"}  # M39 T1
    daily = m["daily"]
    assert len(daily) == 14
    # NOW is 12:00 UTC on 11 Dec, 07:00 in New York: today is 11 Dec
    days = [d["day"] for d in daily]
    assert days[-1] == "2026-12-11"
    assert days[0] == "2026-11-28"
    assert days == sorted(days)
    assert [date.fromisoformat(d) for d in days] == [
        date(2026, 11, 28) + timedelta(days=i) for i in range(14)
    ]
    for d in daily:
        assert set(d) == DAILY_KEYS
        assert d["runs"] == 0
        assert d["cost_usd"] == 0.0
        assert d["median_run_minutes"] is None


def test_runs_and_calls_counted_on_their_local_day(eng: Fake, clock: Clock) -> None:
    day = timedelta(days=1)
    # 11 Dec 03:00 UTC is 10 Dec 22:00 in New York: counted on 10 Dec
    evening = NOW - timedelta(hours=9)
    _run(eng, clock, "r-20261210-aaaaaa", timedelta(hours=9), 10, "delivered")
    _run(eng, clock, "r-20261210-bbbbbb", timedelta(hours=9, minutes=1), 30, "stopped")
    _run(eng, clock, "r-20261210-cccccc", day, 0, "waiting")  # 10 Dec 07:00
    _run(eng, clock, "r-20261211-dddddd", timedelta(hours=1), 4, "delivered")  # today
    _run(eng, clock, "r-20261120-eeeeee", 21 * day, 5, "delivered")  # before the 14 days

    _call(eng, "r-20261210-aaaaaa", NOW - evening, 0.5)
    _call(eng, "r-20261210-aaaaaa", NOW - evening, 0.25, tokens=(10, 5))
    _call(eng, "r-20261210-aaaaaa", NOW - evening, None, "unknown", (None, None))
    _call(eng, "r-20261210-aaaaaa", NOW - evening, 0.0, "local", (1000, None))
    _call(eng, "r-20261211-dddddd", timedelta(minutes=10), 1.0)
    _call(eng, "r-20261120-eeeeee", 21 * day, 9.0)

    m = dashboard.metrics(eng, now=NOW)
    by = _by_day(m)
    dec10, dec11 = by["2026-12-10"], by["2026-12-11"]
    assert dec10["runs"] == 3
    assert dec10["delivered"] == 1
    assert dec10["stopped"] == 1
    assert dec10["cost_usd"] == pytest.approx(0.75)
    assert dec10["unknown_cost_calls"] == 1
    assert dec10["model_calls"] == 4
    assert dec10["local_calls"] == 1
    assert dec10["tokens"] == 150 + 15 + 1000
    assert dec10["median_run_minutes"] == pytest.approx(20.0)  # of 10 and 30

    assert dec11["runs"] == 1
    assert dec11["delivered"] == 1
    assert dec11["cost_usd"] == pytest.approx(1.0)
    assert dec11["unknown_cost_calls"] == 0
    assert dec11["model_calls"] == 1
    assert dec11["median_run_minutes"] == pytest.approx(4.0)

    others = [d for k, d in by.items() if k not in ("2026-12-10", "2026-12-11")]
    assert all(d["runs"] == 0 and d["model_calls"] == 0 for d in others)
    assert sum(d["runs"] for d in m["daily"]) == 4  # the 21-day-old run is outside

    # the old fields are as before
    assert m["runs_7d"] == 4
    assert m["cost_30d_usd"] == pytest.approx(10.75)
    assert m["unknown_cost_calls_30d"] == 1


def test_a_day_with_only_unknown_costs_is_not_zero_known_and_unknown(eng: Fake) -> None:
    _call(eng, "r-20261211-aaaaaa", timedelta(hours=1), None, "unknown")
    today = _by_day(dashboard.metrics(eng, now=NOW))["2026-12-11"]
    assert today["unknown_cost_calls"] == 1
    assert today["model_calls"] == 1
    assert today["cost_usd"] == 0.0  # the known cost; the unknown one is counted, not summed


def test_utc_midnight_is_not_the_day_boundary(eng: Fake) -> None:
    # 11 Dec 04:59 UTC is 23:59 on 10 Dec in New York; 05:00 UTC is 00:00 on 11 Dec
    before = datetime(2026, 12, 11, 4, 59, tzinfo=UTC)
    after = datetime(2026, 12, 11, 5, 0, tzinfo=UTC)
    _call(eng, "r-20261211-aaaaaa", NOW - before, 0.125)
    _call(eng, "r-20261211-aaaaaa", NOW - after, 2.0)
    by = _by_day(dashboard.metrics(eng, now=NOW))
    assert by["2026-12-10"]["cost_usd"] == pytest.approx(0.125)
    assert by["2026-12-11"]["cost_usd"] == pytest.approx(2.0)
