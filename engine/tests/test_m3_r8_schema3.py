"""M3 R8: record schema 3 (ADR-003 section 6): a v2 database migrates to v3 keeping every
row; `migrate` is idempotent; `rule_history` is ordered."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app_factory.caps import Caps
from app_factory.record import SCHEMA_VERSION, migrate, open_record


def _make_v2(path: Path) -> None:
    """A version-2 record with rows in every table: today's schema without `rule_status`."""
    rec = open_record(path)
    try:
        rec.create_run("r1", "an idea", Caps())
        attempt = rec.stage_started("r1", "intake", 0)
        rec.stage_finished("r1", "intake", 0, attempt, "ok")
        rec.append_event("r1", "run_started", None, {"source": "typed"})
        rec.record_approval("r1", "spec", "approve", "t", "int-1")
    finally:
        rec.close()
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE IF EXISTS rule_status")
        conn.execute("UPDATE schema_version SET version = 2")


def _counts(path: Path) -> dict[str, int]:
    with sqlite3.connect(path) as conn:
        return {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("runs", "stages", "events", "approvals")
        }


def test_schema_version_is_at_least_3() -> None:
    assert SCHEMA_VERSION >= 3  # 4 since M2 (ADR-004 10.6)


def test_a_v2_record_migrates_to_v3_keeping_every_row(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    _make_v2(path)
    before = _counts(path)
    assert before == {"runs": 1, "stages": 1, "events": 1, "approvals": 1}
    rec = open_record(path)
    try:
        assert rec.schema_version() == SCHEMA_VERSION
        rec.add_rule_status("demo-001", "approved", "seed", "engine", "seeded")
        assert [h["decision"] for h in rec.rule_history("demo-001")] == ["seed"]
    finally:
        rec.close()
    assert _counts(path) == before


def test_migrate_is_idempotent(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        rec.add_rule_status("demo-001", "approved", "seed", "engine", "seeded")
        assert rec.migrate() == SCHEMA_VERSION
        assert rec.migrate() == SCHEMA_VERSION
        with sqlite3.connect(rec.path) as conn:
            assert migrate(conn) == SCHEMA_VERSION
            assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone() == (1,)
            assert conn.execute("SELECT COUNT(*) FROM rule_status").fetchone() == (1,)
    finally:
        rec.close()


def test_rule_history_is_ordered_and_per_rule(tmp_path: Path) -> None:
    # A clock that goes backwards: the order is the order of writing, not of `at`.
    times = iter(datetime(2026, 12, 4, 12, tzinfo=UTC) - timedelta(seconds=s) for s in range(10))
    rec = open_record(tmp_path / "f.sqlite", clock=lambda: next(times))
    try:
        rec.add_rule_status(
            "learned-001", "proposed", "propose", "learn", "from a correction", "r1"
        )
        rec.add_rule_status("demo-001", "approved", "seed", "engine", "seeded")
        rec.add_rule_status("learned-001", "approved", "approve", "cli", "approved")
        rec.add_rule_status("learned-001", "retired", "retire", "api", "no longer wanted")
        history = rec.rule_history("learned-001")
        assert [h["decision"] for h in history] == ["propose", "approve", "retire"]
        assert set(history[0]) == {"at", "status", "decision", "by", "reason", "run_id"}
        assert history[0]["run_id"] == "r1"
        assert history[0]["at"].endswith("Z")
        assert rec.rule_history("nope") == []
    finally:
        rec.close()
