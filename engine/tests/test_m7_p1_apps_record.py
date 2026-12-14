"""P1 (ADR-013 section 1): record schema 7. Tables `apps`, `requests_in`, `request_sources`
and the run columns `app_id`, `kind`, `request`, `commit_sha`; a schema-6 record migrates and
every old run gets its own app; the backfill fills title and commit from checkpoints where it
can; migrating twice changes nothing; an app with no recorded commit refuses follow-ups."""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app_factory.config import Settings
from app_factory.errors import FollowUpRefusedError
from app_factory.record import SCHEMA_VERSION, migrate, open_record
from apps_helpers import deliver_new, harness

OLD_RUNS = """
CREATE TABLE schema_version (version INTEGER NOT NULL);
INSERT INTO schema_version VALUES (6);
CREATE TABLE runs (
    id TEXT PRIMARY KEY, idea TEXT NOT NULL, created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL, status TEXT NOT NULL, stop_reason TEXT, caps TEXT NOT NULL,
    owner_pid INTEGER, owner_started INTEGER, owner_thread INTEGER, model_server TEXT,
    source TEXT
);
"""
LONG_IDEA = "a page that counts cups of tea, " * 4
PHONE = {"kind": "phone", "idea_id": "idea-007", "title": "Tea"}


def _old_record(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(OLD_RUNS)
        conn.execute(
            "INSERT INTO runs (id, idea, created_at, updated_at, status, caps)"
            " VALUES ('r-20261201-aaaaaa', ?, '2026-12-01T10:00:00.000Z',"
            " '2026-12-01T11:00:00.000Z', 'delivered', '{}')",
            (LONG_IDEA,),
        )
        conn.execute(
            "INSERT INTO runs (id, idea, created_at, updated_at, status, caps, source)"
            " VALUES ('r-20261202-bbbbbb', 'tea timer', '2026-12-02T10:00:00.000Z',"
            " '2026-12-02T10:30:00.000Z', 'stopped', '{}', ?)",
            (json.dumps(PHONE),),
        )


def _rows(path: Path, sql: str) -> list[tuple[Any, ...]]:
    with sqlite3.connect(path) as conn:
        return [tuple(r) for r in conn.execute(sql).fetchall()]


def test_a_fresh_record_has_schema_7_tables_and_columns(tmp_path: Path) -> None:
    assert SCHEMA_VERSION >= 7  # 8 since M14 (ADR-018 section 2.1)
    path = tmp_path / "r.sqlite"
    open_record(path).close()
    tables = {r[0] for r in _rows(path, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"apps", "requests_in", "request_sources"} <= tables
    runs = {r[1] for r in _rows(path, "PRAGMA table_info(runs)")}
    assert {"app_id", "kind", "request", "commit_sha"} <= runs
    apps = [r[1] for r in _rows(path, "PRAGMA table_info(apps)")]
    assert apps == ["id", "title", "created_at", "updated_at", "workspace", "origin"]
    requests = {r[1] for r in _rows(path, "PRAGMA table_info(requests_in)")}
    assert requests >= {
        "id",
        "source",
        "bug_id",
        "idea_id",
        "app_id",
        "kind",
        "text",
        "title",
        "reported_on",
        "pulled_at",
        "run_id",
        "started_by",
        "started_at",
    }
    # unique on (source, bug_id)
    with sqlite3.connect(path) as conn:
        insert = (
            "INSERT OR IGNORE INTO requests_in (source, bug_id, kind, text, title, pulled_at)"
            " VALUES ('s', 1, 'fix', 't', 't', 'now')"
        )
        assert conn.execute(insert).rowcount == 1
        assert conn.execute(insert).rowcount == 0
    assert {r[1] for r in _rows(path, "PRAGMA table_info(request_sources)")} >= {
        "source",
        "baseline",
    }


def test_a_schema_6_record_gives_every_old_run_its_own_app(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    _old_record(path)
    rec = open_record(path)
    try:
        assert rec.schema_version() == SCHEMA_VERSION
        runs = {r.run_id: r for r in rec.runs()}
        assert set(runs) == {"r-20261201-aaaaaa", "r-20261202-bbbbbb"}
        app_ids = {r.app_id for r in runs.values()}
        assert len(app_ids) == 2 and None not in app_ids
        for run in runs.values():
            assert run.kind == "new"
            assert run.request is None
            assert re.fullmatch(r"a-\d{8}-[0-9a-f]{6}", str(run.app_id))
            assert rec.commit_of(run.run_id) is None
        first = rec.app(str(runs["r-20261201-aaaaaa"].app_id))
        assert first is not None
        assert first["title"] == " ".join(LONG_IDEA.split())[:60]
        assert first["workspace"] == "r-20261201-aaaaaa"
        assert first["origin"] is None
        assert first["state"] == "delivered"
        assert first["head"] is None
        assert first["app_id"].startswith("a-20261201-")
        second = rec.app(str(runs["r-20261202-bbbbbb"].app_id))
        assert second is not None
        assert second["origin"] == PHONE
        assert second["state"] == "stopped"
    finally:
        rec.close()


def test_migrating_twice_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    _old_record(path)
    open_record(path).close()
    apps = _rows(path, "SELECT * FROM apps ORDER BY id")
    runs = _rows(path, "SELECT * FROM runs ORDER BY id")
    rec = open_record(path)
    try:
        assert rec.migrate() == SCHEMA_VERSION
    finally:
        rec.close()
    with sqlite3.connect(path) as conn:
        assert migrate(conn) == SCHEMA_VERSION
    assert _rows(path, "SELECT * FROM apps ORDER BY id") == apps
    assert _rows(path, "SELECT * FROM runs ORDER BY id") == runs
    assert len(apps) == 2


def _make_old(settings: Settings, run_id: str) -> None:
    """Turn a run delivered by this engine into one from before schema 7: no app, no kind,
    no commit, schema version 6."""
    with sqlite3.connect(settings.record_path) as conn:
        conn.execute("DELETE FROM apps")
        conn.execute("UPDATE runs SET app_id = NULL, kind = NULL, commit_sha = NULL")
        conn.execute("UPDATE schema_version SET version = 6")
    assert run_id


def test_the_backfill_fills_title_and_commit_from_the_checkpoint(tmp_settings: Settings) -> None:
    h = harness(tmp_settings)
    try:
        _, run_id = deliver_new(h.engine, "a todo app for the kitchen")
        commit = h.engine.state(run_id).values["delivered"]["commit"]
    finally:
        h.engine.close()
    _make_old(tmp_settings, run_id)
    h = harness(tmp_settings)
    try:
        rec = h.engine.record
        assert rec.schema_version() == SCHEMA_VERSION
        assert rec.commit_of(run_id) == commit
        app_id = rec.app_of(run_id)
        assert app_id is not None
        app = rec.app(app_id)
        assert app is not None
        assert app["title"] == "Scripted app"  # the spec's title
        assert app["head"] == commit
        assert app["workspace"] == run_id
        # a follow-up can start on it
        follow = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
        assert h.engine.view(follow).waiting_for == "spec"
    finally:
        h.engine.close()


def test_an_app_with_no_recorded_commit_refuses_follow_ups(tmp_settings: Settings) -> None:
    # A delivered old run whose checkpoint is gone: the backfill cannot fill it.
    _old_record(tmp_settings.record_path)
    h = harness(tmp_settings)
    try:
        rec = h.engine.record
        app_id = rec.app_of("r-20261201-aaaaaa")
        assert app_id is not None
        assert rec.commit_of("r-20261201-aaaaaa") is None
        before = len(rec.runs())
        with pytest.raises(FollowUpRefusedError) as info:
            h.engine.start_follow_up(app_id, "add a dark mode", "feature")
        assert info.value.reason == "no delivered commit recorded"
        assert len(rec.runs()) == before
    finally:
        h.engine.close()
