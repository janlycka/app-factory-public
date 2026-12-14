"""The approvals table agrees with the decision the graph actually took: after a kill
inside an approval node, a re-answer with another decision for the same interrupt replaces
the row; the same decision again (a resumed node, `by="unknown"`) keeps the first row."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory.caps import Caps
from app_factory.record import SCHEMA_VERSION, Record, open_record


@pytest.fixture
def rec(tmp_path: Path) -> Iterator[Record]:
    r = open_record(tmp_path / "factory.sqlite")
    r.create_run("r1", "an idea", Caps())
    yield r
    r.close()


def _rows(rec: Record) -> list[tuple[str, str, str, str | None]]:
    with sqlite3.connect(rec.path) as conn:
        return conn.execute(
            'SELECT kind, decision, "by", interrupt_id FROM approvals ORDER BY id'
        ).fetchall()


def test_reanswer_with_another_decision_replaces_the_row(rec: Record) -> None:
    rec.record_approval("r1", "spec", "approve", "api", "int-1")
    rec.record_approval("r1", "spec", "reject", "cli", "int-1")
    assert _rows(rec) == [("spec", "reject", "cli", "int-1")]
    assert rec.has_approval("r1", "spec", "approve") is False
    assert rec.has_approval("r1", "spec", "reject") is True


def test_same_decision_again_keeps_the_first_row(rec: Record) -> None:
    rec.record_approval("r1", "spec", "approve", "api", "int-1")
    rec.record_approval("r1", "spec", "approve", "unknown", "int-1")
    assert _rows(rec) == [("spec", "approve", "api", "int-1")]


def test_other_interrupts_are_kept(rec: Record) -> None:
    rec.record_approval("r1", "result", "correct", "api", "int-1")
    rec.record_approval("r1", "result", "accept", "api", "int-2")
    assert len(_rows(rec)) == 2


def test_a_version_1_record_gains_the_commit_column(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
        conn.execute("INSERT INTO schema_version VALUES (1)")
        conn.execute(
            "CREATE TABLE approvals (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,"
            ' kind TEXT NOT NULL, decision TEXT NOT NULL, "by" TEXT NOT NULL, at TEXT NOT NULL,'
            " interrupt_id TEXT, UNIQUE (run_id, kind, interrupt_id))"
        )
    r = open_record(path)
    try:
        assert r.schema_version() == SCHEMA_VERSION
        r.create_run("r1", "idea", Caps())
        r.record_approval("r1", "publish", "approve", "t", None, commit="abc")
        assert r.approval_commits("r1", "publish", "approve") == ["abc"]
    finally:
        r.close()
