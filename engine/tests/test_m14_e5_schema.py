"""E5 (ADR-018 sections 1.3, 2.1, 3.3): schema 8. A schema-7 record opens, gains `target`,
`rules_applied`, `rules_overridden` and `stage_tiers` (NULL for its runs), and opening it
again changes nothing; `Record.model_calls` rows carry `at` and `error`."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app_factory.caps import Caps
from app_factory.record import SCHEMA_VERSION, open_record
from app_factory.types import ModelCallRecord

NEW_COLUMNS = ("target", "rules_applied", "rules_overridden", "stage_tiers")


def _columns(path: Path) -> set[str]:
    with sqlite3.connect(path) as conn:
        return {r[1] for r in conn.execute("PRAGMA table_info(runs)").fetchall()}


def _dump(path: Path) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


def _schema_7(path: Path) -> None:
    """A record as schema 7 left it: two runs, no schema-8 columns, version 7."""
    rec = open_record(path)
    try:
        rec.create_run("r-20261201-aaaaaa", "a todo app", Caps())
        rec.create_run("r-20261202-bbbbbb", "a stopwatch", Caps())
    finally:
        rec.close()
    conn = sqlite3.connect(path)
    try:
        for column in NEW_COLUMNS:
            conn.execute(f"ALTER TABLE runs DROP COLUMN {column}")
        conn.execute("UPDATE schema_version SET version = 7")
        conn.commit()
    finally:
        conn.close()


def test_schema_is_8() -> None:
    assert SCHEMA_VERSION == 8


def test_a_schema_7_record_gains_the_columns_null_for_its_runs(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    _schema_7(path)
    assert not set(NEW_COLUMNS) & _columns(path)
    rec = open_record(path)
    try:
        assert rec.schema_version() == 8
        assert set(NEW_COLUMNS) <= _columns(path)
        for run_id in ("r-20261201-aaaaaa", "r-20261202-bbbbbb"):
            assert rec.stage_tiers(run_id) is None
            assert rec.plan_facts(run_id) == {
                "target": None,
                "rules_applied": None,
                "rules_overridden": None,
            }
    finally:
        rec.close()
    with sqlite3.connect(path) as conn:
        rows = conn.execute(
            "SELECT target, rules_applied, rules_overridden, stage_tiers FROM runs"
        ).fetchall()
    assert rows == [(None, None, None, None)] * 2


def test_opening_it_again_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    _schema_7(path)
    open_record(path).close()
    first = _dump(path)
    rec = open_record(path)
    try:
        assert rec.migrate() == 8
    finally:
        rec.close()
    assert _dump(path) == first


def test_model_calls_rows_carry_at_and_error(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "r.sqlite")
    try:
        rec.create_run("r-20261207-cccccc", "x", Caps())
        at = datetime(2026, 12, 7, 1, 2, 3, 4000, tzinfo=UTC)
        call = ModelCallRecord(
            role="shape",
            model_id="m",
            at=at,
            duration_ms=10,
            outcome="error",
            cost_status="unknown",
            error="ModelDeadlineError",
        )
        rec.sink("r-20261207-cccccc", "shape", 0, 1).book(call)
        (row,) = rec.model_calls("r-20261207-cccccc")
        assert row["at"] == "2026-12-07T01:02:03.004Z"
        assert row["error"] == "ModelDeadlineError"
        assert row["cost_usd"] is None
    finally:
        rec.close()
