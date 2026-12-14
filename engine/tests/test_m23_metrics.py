"""M23 E3 (ADR-026): `GET /metrics` from the record.

Runs on a record with a set clock: delivered and stopped runs at known times, calls with
known costs, a `local` call and an unknown-cost call. Counts by the run's `created_at`
over 7 and 30 days; costs from booked calls; an unknown cost is counted, never as 0."""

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
from app_factory.types import ModelCallRecord

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
KEYS = {
    "runs_7d",
    "delivered_7d",
    "stopped_7d",
    "delivered_rate_30d",
    "cost_today_usd",
    "cost_7d_usd",
    "cost_30d_usd",
    "unknown_cost_calls_30d",
    "model_calls_7d",
    "local_calls_7d",
    "tokens_7d",
    "median_run_minutes_30d",
    "apps",
    "rules_approved",
    "vendor_tokens_7d",  # M37 D5
    "working_hours_total",  # M37 D7
    "working_hours_7d",
}


class Clock:
    def __init__(self) -> None:
        self.at = NOW

    def __call__(self) -> datetime:
        return self.at


@dataclass
class Fake:
    """What `dashboard.metrics` reads: the record and the rulebook."""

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


def _run(eng: Fake, clock: Clock, run_id: str, ago: timedelta, minutes: float, status: str) -> None:
    clock.at = NOW - ago
    eng.record.create_run(run_id, "a todo app", Caps())
    if status != "running":
        clock.at = NOW - ago + timedelta(minutes=minutes)
        eng.record.set_status(run_id, status)  # type: ignore[arg-type]
        if status in ("delivered", "stopped"):
            eng.record.append_event(run_id, "run_finished", None, {"status": status})
    clock.at = NOW


def _call(
    eng: Fake,
    run_id: str,
    ago: timedelta,
    cost: float | None,
    status: str = "reported",
    tokens: tuple[int | None, int | None] = (100, 50),
) -> None:
    eng.record.sink(run_id, "build", 0, 0).book(
        ModelCallRecord(
            role="builder",
            model_id="m",
            at=NOW - ago,
            duration_ms=10,
            outcome="ok",
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            cost_usd=cost,
            cost_status=status,  # type: ignore[arg-type]
        )
    )


def test_metrics_from_the_record(eng: Fake, clock: Clock) -> None:
    empty = dashboard.metrics(eng, now=NOW)
    # M34 E1 `daily`, M35 S1 `eur_per_usd`, M39 T1 `trend` and `trend_weeks`
    assert set(empty) == KEYS | {"daily", "eur_per_usd", "trend", "trend_weeks"}
    assert empty["delivered_rate_30d"] is None
    assert empty["median_run_minutes_30d"] is None
    assert empty["runs_7d"] == 0
    assert empty["cost_30d_usd"] == 0.0

    day = timedelta(days=1)
    _run(eng, clock, "r-20261210-aaaaaa", day, 10, "delivered")
    _run(eng, clock, "r-20261209-bbbbbb", 2 * day, 30, "stopped")
    _run(eng, clock, "r-20261211-cccccc", timedelta(minutes=5), 0, "waiting")
    _run(eng, clock, "r-20261121-dddddd", 20 * day, 20, "delivered")  # 30 days, not 7
    _run(eng, clock, "r-20261001-eeeeee", 70 * day, 5, "delivered")  # older than 30 days

    _call(eng, "r-20261211-cccccc", timedelta(minutes=1), 0.25)
    _call(eng, "r-20261210-aaaaaa", day, 0.5)
    _call(eng, "r-20261210-aaaaaa", day, 0.0, "local", (1000, None))
    _call(eng, "r-20261209-bbbbbb", 2 * day, None, "unknown", (None, None))
    _call(eng, "r-20261121-dddddd", 20 * day, 1.0)
    _call(eng, "r-20261121-dddddd", 21 * day, None, "unknown")
    _call(eng, "r-20261001-eeeeee", 70 * day, 9.0)
    _call(eng, "r-20261001-eeeeee", 70 * day, None, "unknown")

    m = dashboard.metrics(eng, now=NOW)
    assert m["runs_7d"] == 3
    assert m["delivered_7d"] == 1
    assert m["stopped_7d"] == 1
    # 30 days: delivered a, d; stopped b; c is not finished
    assert m["delivered_rate_30d"] == pytest.approx(2 / 3)
    assert m["cost_7d_usd"] == pytest.approx(0.75)
    assert m["cost_30d_usd"] == pytest.approx(1.75)
    assert m["unknown_cost_calls_30d"] == 2  # never booked as 0, never older than 30 days
    assert m["model_calls_7d"] == 4
    assert m["local_calls_7d"] == 1
    assert m["tokens_7d"] == 150 + 150 + 1000
    assert m["median_run_minutes_30d"] == pytest.approx(20.0)  # of 10, 30, 20
    assert m["apps"] == 5
    rules, _ = eng.rulebook.load()
    assert m["rules_approved"] == sum(1 for r in rules if r.status == "approved")
    assert m["rules_approved"] > 0


def test_cost_today_is_the_local_calendar_day(eng: Fake, clock: Clock) -> None:
    _run(eng, clock, "r-20261211-aaaaaa", timedelta(minutes=30), 5, "delivered")
    local_midnight = datetime.combine(NOW.astimezone().date(), datetime.min.time()).astimezone()
    _call(eng, "r-20261211-aaaaaa", NOW - local_midnight + timedelta(seconds=1), 2.0)
    _call(eng, "r-20261211-aaaaaa", NOW - local_midnight, 0.125)
    _call(eng, "r-20261211-aaaaaa", timedelta(0), None, "unknown")
    m = dashboard.metrics(eng, now=NOW)
    assert m["cost_today_usd"] == pytest.approx(0.125)
    assert m["cost_7d_usd"] == pytest.approx(2.125)
    assert m["unknown_cost_calls_30d"] == 1
