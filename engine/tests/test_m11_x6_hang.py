"""X6, hard rule 4: an outside builder that hangs is killed at the run's time cap
(ADR-017 sections 4.3, 4.4).

The stand-in prints one step, starts a child in its group and a grandchild that leaves the
group with `setsid` (both carry the mark), then sleeps. With 3 s of time left, all of them
are gone within `KILL_GRACE + 2 s` after the deadline (this test's own `/proc` scan), one
process was killed outside the group, the mark scan repeats until a pass finds none (a
grandchild that forks once more is also gone), the run stops with `cap:time`, the step
seen plus one `deadline` row are booked, and `outside-current.json` is gone.

Switch-off: `off_rule4_outside_group` (`stop_group` does nothing): every test here goes
red.
"""

import dataclasses
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory import outside_builder
from app_factory.caps import Caps
from app_factory.errors import CapReachedError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    Harness,
    StandIn,
    alive,
    approve,
    engine_for,
    kill_all,
    oc_step,
    oc_text,
    settings_for,
    stand_in,
    write_page,
)

ROOM = 3.0
LIMIT = ROOM + outside_builder.KILL_GRACE + 2.0


def _plan(refork: bool) -> list[list[list[object]]]:
    return [[write_page(), oc_text("working"), oc_step(100, 10, 0.001),
             ["spawn", refork], ["sleep", 600]]]  # fmt: skip


def _pids(fake: StandIn) -> list[int]:
    return [fake.inv(0)["pid"], *fake.pids(0).values()]


@pytest.fixture
def escaped(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """What `stop_group` returned (the module's current guard, switched off or not)."""
    found: list[int] = []
    current = outside_builder.stop_group

    def spy(proc: object, mark: str) -> int:
        n = current(proc, mark)  # type: ignore[arg-type]
        found.append(n)
        return n

    monkeypatch.setattr(outside_builder, "stop_group", spy)
    yield found


@pytest.mark.parametrize("refork", [False, True])
def test_the_group_and_what_left_it_are_killed_at_the_deadline(
    tmp_path: Path, escaped: list[int], refork: bool
) -> None:
    fake = stand_in(tmp_path / "bin", _plan(refork))
    h = Harness(settings_for(tmp_path, fake.program))
    started = time.monotonic()
    pids: list[int] = []
    try:
        with pytest.raises(CapReachedError) as stop:
            OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(
                h.request(room=lambda: (ROOM, 1.5))
            )
        pids = _pids(fake)
        assert len(pids) == (4 if refork else 3)
        left = [p for p in pids if alive(p)]
        assert left == [], "processes outlived the kill"
        assert time.monotonic() - started <= LIMIT
        assert stop.value.reason == "cap:time"
        assert escaped == [2 if refork else 1]
        rows = [(c.role, c.outcome, c.cost_status) for c in h.sink.calls]
        assert rows == [
            ("builder:r0:o1:s1", "ok", "reported"),
            ("builder:r0:o1:s2", "deadline", "unknown"),
        ]
        assert not (h.artifacts / outside_builder.PROGRESS).exists()
        assert not (h.workspace / ".git").exists()
        (row,) = h.steps
        assert row["tools"] == ["outside"] and row["probed"] is False
    finally:
        kill_all(pids or _maybe_pids(fake))


def _maybe_pids(fake: StandIn) -> list[int]:
    try:
        return _pids(fake)
    except (OSError, ValueError):
        return []


def test_the_run_stops_with_cap_time(tmp_path: Path, escaped: list[int]) -> None:
    fake = stand_in(tmp_path / "bin", _plan(False))
    settings = dataclasses.replace(
        settings_for(tmp_path, fake.program), caps=Caps(max_seconds=ROOM)
    )
    engine = engine_for(settings)
    pids: list[int] = []
    try:
        run_id = engine.start("a shopping list")
        started = time.monotonic()
        view = engine.answer(run_id, "spec", approve(), "t")
        pids = _pids(fake)
        assert [p for p in pids if alive(p)] == []
        assert time.monotonic() - started <= LIMIT
        assert escaped == [1]
        assert view.summary.status == "stopped"
        assert view.summary.stop_reason == "cap:time"
        calls = [c for c in engine.record.model_calls(run_id) if c["stage"] == "build"]
        assert [(c["role"], c["outcome"], c["cost_status"]) for c in calls] == [
            ("builder:r0:o1:s1", "ok", "reported"),
            ("builder:r0:o1:s2", "deadline", "unknown"),
        ]
        art = settings.artifacts_dir / run_id
        assert not (art / outside_builder.PROGRESS).exists()
        events = [e.type for e in engine.record.events_after(0, run_id)]
        assert events[-2:] == ["run_stopped", "run_finished"]
    finally:
        engine.close()
        kill_all(pids or _maybe_pids(fake))
