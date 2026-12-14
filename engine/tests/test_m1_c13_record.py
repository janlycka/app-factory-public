"""C13: the run record (ADR-002 section 5)."""

import sqlite3
import subprocess
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app_factory import caps as caps_mod
from app_factory.caps import Caps
from app_factory.errors import RunNotFoundError
from app_factory.record import SCHEMA_VERSION, Record, migrate, open_record, process_start
from app_factory.types import CallSink, ModelCallRecord, RunUsage

T0 = datetime(2026, 12, 4, 20, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def rec(tmp_path: Path, clock: FakeClock) -> Iterator[Record]:
    r = open_record(tmp_path / "factory.sqlite", clock=clock)
    r.create_run("r1", "an idea", Caps())
    yield r
    r.close()


def call(cost: float | None, status: str = "reported", role: str = "builder:r0") -> ModelCallRecord:
    return ModelCallRecord.model_validate(
        {
            "role": role,
            "model_id": "scripted-builder",
            "at": T0,
            "duration_ms": 12,
            "outcome": "ok",
            "cost_usd": cost,
            "cost_status": status if cost is not None else "unknown",
        }
    )


def set_owner(path: Path, run_id: str, pid: int, started: int | None, thread: int = 1) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute(
            "UPDATE runs SET owner_pid = ?, owner_started = ?, owner_thread = ? WHERE id = ?",
            (pid, started, thread, run_id),
        )


def owner(path: Path, run_id: str) -> tuple[object, ...]:
    with sqlite3.connect(path) as conn:
        return tuple(
            conn.execute(
                "SELECT owner_pid, owner_started, owner_thread FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
        )


# --- schema ---


def test_schema_version_row(record: Record) -> None:
    with sqlite3.connect(record.path) as conn:
        rows = conn.execute("SELECT version FROM schema_version").fetchall()
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert rows == [(SCHEMA_VERSION,)]
    assert mode == "wal"
    assert record.schema_version() == SCHEMA_VERSION


def test_migrate_is_idempotent(record: Record) -> None:
    record.create_run("r1", "idea", Caps())
    assert record.migrate() == SCHEMA_VERSION
    assert record.migrate() == SCHEMA_VERSION
    reopened = open_record(record.path)
    with sqlite3.connect(record.path) as conn:
        assert migrate(conn) == SCHEMA_VERSION
        assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone() == (1,)
    assert reopened.run("r1") is not None
    reopened.close()


# --- events ---


def test_events_after_order_filter_limit(rec: Record) -> None:
    rec.create_run("r2", "other", Caps())
    seqs = []
    for i in range(6):
        run_id = "r1" if i % 2 == 0 else "r2"
        seq = rec.append_event(run_id, "stage_started", "shape", {"round": 0, "attempt": i})
        assert seq is not None
        seqs.append(seq)
    assert seqs == sorted(seqs)
    every = rec.events_after(0)
    assert [e.seq for e in every] == seqs
    assert [e.seq for e in rec.events_after(seqs[2])] == seqs[3:]
    only_r1 = rec.events_after(0, run_id="r1")
    assert [e.run_id for e in only_r1] == ["r1"] * 3
    assert [e.data["attempt"] for e in only_r1] == [0, 2, 4]
    assert [e.seq for e in rec.events_after(0, limit=2)] == seqs[:2]
    assert [e.seq for e in rec.events_after(seqs[0], run_id="r2", limit=1)] == [seqs[1]]
    assert every[0].at == T0
    assert every[0].type == "stage_started"
    assert every[0].stage == "shape"


def test_duplicate_dedupe_key_is_ignored(rec: Record) -> None:
    first = rec.append_event("r1", "waiting_for_approval", None, {"kind": "spec"}, "r1:spec:w:1")
    again = rec.append_event("r1", "waiting_for_approval", None, {"kind": "spec"}, "r1:spec:w:1")
    other = rec.append_event("r1", "waiting_for_approval", None, {"kind": "spec"}, "r1:spec:w:2")
    assert first is not None
    assert again is None
    assert other is not None and other > first
    assert len(rec.events_after(0)) == 2


def test_events_without_dedupe_key_all_kept(rec: Record) -> None:
    rec.append_event("r1", "run_started", None, {})
    rec.append_event("r1", "run_started", None, {})
    assert len(rec.events_after(0)) == 2


def test_unknown_event_type_refused(rec: Record) -> None:
    with pytest.raises(ValueError):
        rec.append_event("r1", "something", None, {})


# --- claim ---


@pytest.fixture
def sleeper() -> Iterator[subprocess.Popen[bytes]]:
    proc = subprocess.Popen(["sleep", "30"])
    yield proc
    proc.kill()
    proc.wait()


def test_claim_unowned_and_again_by_same_thread(rec: Record) -> None:
    assert rec.claim("r1") is True
    assert rec.claim("r1") is True


def test_claim_refuses_live_other_process(rec: Record, sleeper: subprocess.Popen[bytes]) -> None:
    started = process_start(sleeper.pid)
    assert started is not None
    set_owner(rec.path, "r1", sleeper.pid, started)
    assert rec.claim("r1") is False
    assert owner(rec.path, "r1")[0] == sleeper.pid


def test_claim_takes_run_of_dead_process(rec: Record) -> None:
    proc = subprocess.Popen(["sleep", "30"])
    started = process_start(proc.pid)
    proc.kill()
    proc.wait()
    assert process_start(proc.pid) is None
    set_owner(rec.path, "r1", proc.pid, started)
    assert rec.claim("r1") is True
    assert owner(rec.path, "r1")[0] != proc.pid


def test_claim_takes_run_when_start_time_differs(
    rec: Record, sleeper: subprocess.Popen[bytes]
) -> None:
    started = process_start(sleeper.pid)
    assert started is not None
    set_owner(rec.path, "r1", sleeper.pid, started + 1)  # pid reused by another process
    assert rec.claim("r1") is True


def test_claim_refuses_other_thread_of_this_process(rec: Record) -> None:
    assert rec.claim("r1") is True
    result: list[bool] = []
    t = threading.Thread(target=lambda: result.append(rec.claim("r1")))
    t.start()
    t.join()
    assert result == [False]


def test_release_clears_owner(rec: Record) -> None:
    assert rec.claim("r1") is True
    rec.release("r1")
    assert owner(rec.path, "r1") == (None, None, None)
    result: list[bool] = []
    t = threading.Thread(target=lambda: result.append(rec.claim("r1")))
    t.start()
    t.join()
    assert result == [True]


def test_release_leaves_other_process_claim(rec: Record, sleeper: subprocess.Popen[bytes]) -> None:
    set_owner(rec.path, "r1", sleeper.pid, process_start(sleeper.pid))
    rec.release("r1")
    assert owner(rec.path, "r1")[0] == sleeper.pid


def test_claim_unknown_run(rec: Record) -> None:
    with pytest.raises(RunNotFoundError):
        rec.claim("nope")


# --- runs, stages, usage ---


def test_create_run_caps_status(rec: Record) -> None:
    rec.create_run("r2", "idea", Caps(max_steps=3, max_seconds=4.5))
    assert rec.caps("r2") == Caps(max_steps=3, max_seconds=4.5)
    summary = rec.run("r2")
    assert summary is not None
    assert summary.status == "running"
    assert summary.created_at == T0
    rec.set_status("r2", "stopped", "cap:steps")
    summary = rec.run("r2")
    assert summary is not None
    assert (summary.status, summary.stop_reason) == ("stopped", "cap:steps")
    assert rec.run("nope") is None
    with pytest.raises(RunNotFoundError):
        rec.caps("nope")
    with pytest.raises(RunNotFoundError):
        rec.set_status("nope", "running")


def test_runs_newest_first(rec: Record, clock: FakeClock) -> None:
    clock.advance(1)
    rec.create_run("r2", "idea", Caps())
    assert [r.run_id for r in rec.runs()] == ["r2", "r1"]


def test_stage_attempts_and_finish(rec: Record, clock: FakeClock) -> None:
    assert rec.stage_started("r1", "build", 0) == 1
    clock.advance(2)
    rec.stage_finished("r1", "build", 0, 1, "failed", "EngineError")
    assert rec.stage_started("r1", "build", 0) == 2
    assert rec.stage_started("r1", "build", 1) == 1
    rows = rec.stages("r1")
    assert [(r.stage, r.round, r.attempt, r.outcome) for r in rows] == [
        ("build", 0, 1, "failed"),
        ("build", 0, 2, None),
        ("build", 1, 1, None),
    ]
    assert rows[0].duration_ms == 2000
    assert rows[0].error == "EngineError"
    assert rows[1].duration_ms is None
    with pytest.raises(LookupError):
        rec.stage_finished("r1", "build", 0, 1, "ok")


def test_usage(rec: Record, clock: FakeClock) -> None:
    a = rec.stage_started("r1", "shape", 0)
    rec.sink("r1", "shape", 0, a).book(call(0.25))
    rec.sink("r1", "shape", 0, a).book(call(None))
    clock.advance(1.5)
    rec.stage_finished("r1", "shape", 0, a, "failed", "EngineError")
    rec.stage_started("r1", "shape", 0)  # open: its time so far counts (rule 4 in a stage)
    clock.advance(10)
    assert rec.usage("r1") == RunUsage(
        steps=2,
        seconds=11.5,
        cost_known_usd=0.25,
        unknown_calls=1,
        failed_attempts={"shape:0": 1},
    )
    assert rec.usage("nope") == RunUsage()


def test_close_killed(rec: Record, clock: FakeClock) -> None:
    rec.stage_started("r1", "build", 0)
    clock.advance(3)
    rec.append_event("r1", "model_call", "build", {})
    clock.advance(100)  # the process was dead for this long: not working time
    assert rec.close_killed("r1") == 1
    assert rec.close_killed("r1") == 0
    (row,) = rec.stages("r1")
    assert row.outcome == "killed"
    assert row.duration_ms == 3000
    assert rec.usage("r1").seconds == 3.0


def test_close_killed_without_events_uses_started_at(rec: Record, clock: FakeClock) -> None:
    rec.append_event("r1", "run_started", None, {})
    clock.advance(5)
    rec.stage_started("r1", "build", 0)  # its start is after the run's latest event
    clock.advance(5)
    assert rec.close_killed("r1") == 1
    (row,) = rec.stages("r1")
    assert row.duration_ms == 0


def test_sink_books_call_and_event(rec: Record) -> None:
    attempt = rec.stage_started("r1", "review", 1)
    sink: CallSink = rec.sink("r1", "review", 1, attempt)
    sink.book(call(0.1, role="reviewer:r1"))
    (event,) = rec.events_after(0)
    assert event.type == "model_call"
    assert event.stage == "review"
    assert event.data == {
        "role": "reviewer:r1",
        "model_id": "scripted-builder",
        "outcome": "ok",
        "duration_ms": 12,
        "cost_usd": 0.1,
        "cost_status": "reported",
        "server": "scripted",  # schema 4 (ADR-004 10.6)
    }
    (row,) = rec.stages("r1")
    assert (row.cost_usd, row.unknown_calls) == (0.1, 0)
    summary = rec.run("r1")
    assert summary is not None
    assert (summary.cost_known_usd, summary.current_stage) == (0.1, "review")


def test_unknown_cost_is_null_not_zero(rec: Record) -> None:
    rec.sink("r1", "shape", 0, 1).book(call(None))
    (event,) = rec.events_after(0)
    assert event.data["cost_usd"] is None
    assert event.data["cost_status"] == "unknown"
    with sqlite3.connect(rec.path) as conn:
        assert conn.execute("SELECT cost_usd FROM model_calls").fetchall() == [(None,)]


def test_sink_budget(tmp_path: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch) -> None:
    r = open_record(tmp_path / "f.sqlite", clock=clock)
    r.create_run("r1", "idea", Caps(max_cost_usd=1.0))
    sink = r.sink("r1", "build", 0, 1)
    assert sink.budget() is None
    sink.book(call(None))
    assert sink.budget() is None
    sink.book(call(None))
    assert sink.budget() == "cap:cost"
    # called through the module, so a switch-off plugin can patch it
    monkeypatch.setattr(caps_mod, "check_budget", lambda caps, usage: None)
    assert sink.budget() is None
    r.close()


def test_current_stage_prefers_open_row(rec: Record) -> None:
    rec.stage_started("r1", "build", 0)
    rec.stage_started("r1", "checks", 0)
    rec.stage_finished("r1", "checks", 0, 1, "ok")
    summary = rec.run("r1")
    assert summary is not None
    assert summary.current_stage == "build"


def test_approvals(rec: Record) -> None:
    assert rec.has_approval("r1", "spec", "approve") is False
    rec.record_approval("r1", "spec", "approve", "cli", "int-1")
    rec.record_approval("r1", "spec", "approve", "cli", "int-1")
    assert rec.has_approval("r1", "spec", "approve") is True
    assert rec.has_approval("r1", "result", "accept") is False
    with sqlite3.connect(rec.path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM approvals").fetchone() == (1,)


def test_timestamps_are_utc_z(rec: Record) -> None:
    with sqlite3.connect(rec.path) as conn:
        (created,) = conn.execute("SELECT created_at FROM runs").fetchone()
    assert created == "2026-12-04T20:00:00.000Z"


def test_two_records_share_a_file(rec: Record) -> None:
    other = open_record(rec.path)
    seq = other.append_event("r1", "run_started", None, {})
    assert [e.seq for e in rec.events_after(0)] == [seq]
    other.close()
